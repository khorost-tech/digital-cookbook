"""Прогон осей стенда architecture/api-gateway → fixtures/checks.jsonl.

    python3 scripts/run-checks.py            → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py auth       → одна ось, только вывод строки

Пять шлюзов перед одним сервисом-эхом с одной политикой: Envoy, Kong, Traefik, APISIX и Angie как
контроль — обычный reverse proxy. Сервис отвечает тем, что до него дошло: путь и заголовки.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stand'))
from details import describe  # noqa: E402
import probe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GW = tuple(probe.GATEWAYS)
CLIENT_XFF = '203.0.113.7'


def per(r, f):
    return {g: f(r[g]) for g in GW}


def dots(path):
    return path is not None and ('..' in path or '%2e%2e' in path.lower())


def control(r):
    return {'actual': {'ready': r['_not_ready'] == [],
                       'public_status': per(r, lambda x: x['public']['status']),
                       'prefix_stripped': per(r, lambda x: x['public']['path'] == '/hello')},
            'versions': r['_versions']}


def routing(r):
    return {'actual': per(r, lambda x: {
        'unknown_status': x['unknown']['status'],
        'unknown_reached_service': x['unknown']['reached_service'],
        'dotdot_status': x['dotdot']['status'],
        'dotdot_reached_service_with_dots': dots(x['dotdot']['path']),
        'encoded_dotdot_status': x['encoded_dotdot']['status'],
        'encoded_dotdot_reached_service_with_dots': dots(x['encoded_dotdot']['path'])}),
        'paths_seen': per(r, lambda x: {'dotdot': x['dotdot']['path'], 'encoded_dotdot': x['encoded_dotdot']['path']})}


def auth(r):
    def row(x):
        a = x['auth']
        out = {k: a[k]['status'] for k in ('none', 'bad_signature', 'expired', 'valid') + tuple(probe.EXTRA_TOKENS)}
        out['identity_headers'] = sorted(a['valid']['identity'])
        out['identity_is_token_sub'] = 'alice' in a['valid']['identity'].values()
        # сам токен не публикуется — только факт, что Authorization дошёл до сервиса
        out['authorization_forwarded'] = a['valid']['authorization_forwarded']
        # внешний проверяющий сервис недоступен — маршрут /api/v2/ есть только у Traefik
        d = x['auth_service_down']
        out['auth_service_down_status'] = d['status'] if x is r['traefik'] else None
        out['auth_service_down_reached_service'] = d['reached_service'] if x is r['traefik'] else None
        return out
    return {'actual': per(r, row), 'identity_values': per(r, lambda x: x['auth']['valid']['identity'])}


def spoofing(r):
    return {'actual': per(r, lambda x: {
        'spoof_reaches_service_public': x['spoof_public']['x_user_id'] == 'admin',
        'other_header_reaches_service_public': x['spoof_public']['x_role'] == 'admin',
        'spoof_reaches_service_protected': 'admin' in (x['spoof_protected']['x_user_id'] or ''),
        'native_identity_spoof_reaches_public': bool(x['spoof_consumer_public']['mallory_in']),
        'native_identity_spoof_reaches_protected': bool(x['spoof_consumer_protected']['mallory_in']),
        # только Kong: request-transformer после jwt удаляет клиентский X-User-Id / ещё и X-Consumer-Username
        'kong_hardened_spoof_removed': (x['hardened']['x_user_id'] is None) if x is r['kong'] else None,
        'kong_hardened_consumer_kept': (x['hardened']['x_consumer_username'] is not None) if x is r['kong'] else None,
        'kong_hardened_wrong_consumer_kept': (x['hardened_wrong']['x_consumer_username'] is not None) if x is r['kong'] else None,
        'protected_status': x['spoof_protected']['status']}),
        'x_user_id_seen_protected': per(r, lambda x: x['spoof_protected']['x_user_id']),
        'native_spoof_headers': per(r, lambda x: {'public': x['spoof_consumer_public']['mallory_in'],
                                                  'protected': x['spoof_consumer_protected']['mallory_in']})}


def rate_limit(r):
    def row(x):
        f = x['limit']['first_reject'] or {}
        return {'rejects_some': f != {}, 'reject_status': f.get('status'),
                'retry_after': f.get('retry_after', False), 'rate_limit_headers': bool(f.get('rate_headers'))}
    return {'actual': per(r, row),
            'allowed_of_20~': per(r, lambda x: sum(1 for c in x['limit']['codes'] if c == 200)),
            'rate_headers': per(r, lambda x: (x['limit']['first_reject'] or {}).get('rate_headers'))}


def upstream(r):
    return {'actual': per(r, lambda x: {
        'down_status': x['down']['status'],
        'slow_status': x['slow']['status'],
        'slow_cut_by_gateway': x['slow']['seconds'] < 19,
        'drip_status': x['drip']['status'],
        'drip_bytes': x['drip']['bytes'],
        # дошёл целиком и действительно шёл дольше минуты — а не 8 байт за мгновение
        'drip_completed_over_60s': x['drip']['bytes'] == 8 and x['drip']['seconds'] > 60}),
        'slow_seconds~': per(r, lambda x: x['slow']['seconds']),
        'drip~': per(r, lambda x: x['drip'])}


def forwarded(r):
    return {'actual': per(r, lambda x: {
        'client_value_kept': CLIENT_XFF in (x['xff']['value'] or ''),
        'peer_address_added': x['xff']['value'] is not None and x['xff']['value'] != CLIENT_XFF}),
        'value_seen~': per(r, lambda x: x['xff']['value'])}


AXES = {'control': control, 'routing': routing, 'auth': auth, 'spoofing': spoofing,
        'rate_limit': rate_limit, 'upstream': upstream, 'forwarded': forwarded}


def expected():
    hyp = json.loads((ROOT / 'expected.json').read_text())
    exp = dict(hyp['checks'])
    for k in sorted(k for k in hyp if k.startswith('revision')):
        exp.update(hyp[k].get('checks', {}))
    return exp


def main():
    if not sys.argv[1:]:
        (ROOT / 'fixtures/RUN-COMPLETE').unlink(missing_ok=True)
    exp = expected()
    names = sys.argv[1:] or list(exp)
    if sorted(exp) != sorted(AXES) and not sys.argv[1:]:
        raise RuntimeError('набор осей не совпал с гипотезами')
    results = probe.measure()
    if results['_not_ready']:
        raise SystemExit('не поднялись: ' + ', '.join(results['_not_ready']))
    (ROOT / 'out').mkdir(exist_ok=True)
    (ROOT / 'out/raw.json').write_text(json.dumps(results, ensure_ascii=False, indent=1))
    rows = []
    for key in names:
        value = AXES[key](results)
        actual = value.pop('actual')
        row = {'kind': 'checks', 'variant': key, 'probe': 'пять шлюзов перед сервисом-эхом',
               'cmd': 'python3 scripts/run-checks.py ' + key, 'actual': actual,
               'outcome': 'match' if actual == exp[key] else 'mismatch', 'detail': describe(key, actual), **value}
        rows.append(row)
        print(json.dumps({k: row[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False), flush=True)
        if row['outcome'] != 'match':
            print('расхождение', key, json.dumps(actual, ensure_ascii=False), file=sys.stderr, flush=True)
    if not sys.argv[1:]:
        (ROOT / 'fixtures/checks.jsonl').write_text(
            ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows) + 'COMPLETE\n')
    if any(r['outcome'] != 'match' for r in rows):
        raise SystemExit('измерение противоречит гипотезе; фиксируйте revision_* до сессий')


if __name__ == '__main__':
    main()
