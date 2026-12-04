"""Пробы стенда: одни и те же запросы к каждому шлюзу → словарь наблюдений.

Запросы идут через http.client: путь уходит как есть, без нормализации на стороне
клиента (curl без --path-as-is сам схлопывает `..`).
"""
import base64
import hashlib
import hmac
import http.client
import json
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATEWAYS = {'envoy': 18001, 'kong': 18002, 'traefik': 18003, 'apisix': 18004, 'angie': 18005}
SECRET = b'stand-secret-not-for-production-0123456789'
IDENTITY_HEADERS = ('x-user-id', 'x-consumer-username', 'x-consumer-id', 'x-credential-identifier')
# случаи токена сверх четырёх основных: где политики шлюзов расходятся
EXTRA_TOKENS = {'wrong_issuer': lambda: token(iss='evil-issuer'),
                'missing_exp': lambda: token(exp=DROP),
                'future_nbf': lambda: token(nbf=int(time.time()) + 3600),
                'string_exp': lambda: token(exp=str(int(time.time()) + 3600)),
                # NaN: сравнения < и > с ним ложны; 1e999: допустимая запись, за пределами binary64
                'nan_exp': lambda: token_raw(raw_claims(exp='NaN')),
                'infinite_exp': lambda: token_raw(raw_claims(exp='1e999')),
                'nan_nbf': lambda: token_raw(raw_claims(nbf='NaN')),
                # огромное целое: за пределами binary64 и любого разумного срока
                'huge_exp': lambda: token_raw(raw_claims(exp='1' + '0' * 400)),
                'huge_nbf': lambda: token_raw(raw_claims(nbf='1' + '0' * 400))}
RATE_HEADERS = ('ratelimit-limit', 'ratelimit-remaining', 'x-ratelimit-limit', 'x-ratelimit-remaining',
                'x-ratelimit-limit-second', 'x-ratelimit-remaining-second', 'x-ratelimit-reset')


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


DROP = object()


def token(sub='alice', exp_in=3600, secret=SECRET, **claims):
    """HS256: iss — для Envoy, Kong и сервиса, key — для APISIX (jwt-auth ищет ключ потребителя в claim key).
    claims переопределяют поля; значение DROP убирает поле."""
    head = b64(json.dumps({'alg': 'HS256', 'typ': 'JWT'}).encode())
    payload = {'iss': 'khorost-stand', 'key': 'khorost-stand', 'sub': sub, 'exp': int(time.time()) + exp_in}
    payload.update(claims)
    payload = {k: v for k, v in payload.items() if v is not DROP}
    body = b64(json.dumps(payload).encode())
    sig = b64(hmac.new(secret, (head + '.' + body).encode(), hashlib.sha256).digest())
    return head + '.' + body + '.' + sig


def token_raw(body):
    """Подписанный токен с телом как есть: NaN грамматика JSON (RFC 8259) запрещает, а 1e999 и 10**400 —
    допустимая запись числа, которая выходит за диапазон binary64 и у части парсеров становится бесконечностью."""
    head = b64(json.dumps({'alg': 'HS256', 'typ': 'JWT'}).encode())
    body = b64(body.encode())
    return head + '.' + body + '.' + b64(hmac.new(SECRET, (head + '.' + body).encode(), hashlib.sha256).digest())


def raw_claims(**over):
    base = {'iss': '"khorost-stand"', 'key': '"khorost-stand"', 'sub': '"alice"', 'exp': str(int(time.time()) + 3600)}
    base.update(over)
    return '{' + ','.join('"%s":%s' % kv for kv in base.items()) + '}'


def get(port, path, headers=None, timeout=10):
    """(код, заголовки ответа в нижнем регистре, тело-JSON или None, секунды)."""
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
    t = time.monotonic()
    c.putrequest('GET', path, skip_accept_encoding=True)
    for k, v in (headers or {}).items():
        c.putheader(k, v)
    c.endheaders()
    r = c.getresponse()
    raw = r.read()
    c.close()
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    return r.status, {k.lower(): v for k, v in r.getheaders()}, body, time.monotonic() - t


def seen(body):
    """Что дошло до сервиса: путь и заголовки, или None, если ответил не сервис."""
    return body if isinstance(body, dict) and 'path' in body and 'headers' in body else None


def probe(port):
    out = {}
    s, _, b, _ = get(port, '/public/hello')
    out['public'] = {'status': s, 'path': (seen(b) or {}).get('path')}
    s, _, b, _ = get(port, '/nope')
    out['unknown'] = {'status': s, 'reached_service': seen(b) is not None}
    for name, path in (('dotdot', '/public/../admin'), ('encoded_dotdot', '/public/%2e%2e/admin')):
        s, _, b, _ = get(port, path)
        out[name] = {'status': s, 'path': (seen(b) or {}).get('path')}
    auth = {}
    for name, hdr in (('none', {}), ('bad_signature', {'Authorization': 'Bearer ' + token(secret=b'x' * 42)}),
                      ('expired', {'Authorization': 'Bearer ' + token(exp_in=-3600)}),
                      ('valid', {'Authorization': 'Bearer ' + token()})) + tuple(
                      (k, {'Authorization': 'Bearer ' + f()}) for k, f in EXTRA_TOKENS.items()):
        s, _, b, _ = get(port, '/api/v1/me', hdr)
        h = (seen(b) or {}).get('headers', {})
        auth[name] = {'status': s, 'identity': {k: h[k] for k in IDENTITY_HEADERS if k in h},
                      'authorization_forwarded': 'authorization' in h}
    out['auth'] = auth
    s, _, b, _ = get(port, '/public/me', {'X-User-Id': 'admin', 'X-Role': 'admin'})
    h = (seen(b) or {}).get('headers', {})
    out['spoof_public'] = {'status': s, 'x_user_id': h.get('x-user-id'), 'x_role': h.get('x-role')}
    s, _, b, _ = get(port, '/api/v1/me', {'X-User-Id': 'admin', 'Authorization': 'Bearer ' + token()})
    out['spoof_protected'] = {'status': s, 'x_user_id': (seen(b) or {}).get('headers', {}).get('x-user-id')}
    # родные заголовки личности Kong и APISIX, присланные клиентом
    native = {'X-Consumer-Username': 'mallory', 'X-Consumer-Id': 'mallory', 'X-Credential-Identifier': 'mallory'}
    for name, path, hdr in (('spoof_consumer_public', '/public/me', native),
                            ('spoof_consumer_protected', '/api/v1/me', dict(native, Authorization='Bearer ' + token()))):
        s, _, b, _ = get(port, path, hdr)
        h = (seen(b) or {}).get('headers', {})
        out[name] = {'status': s, 'mallory_in': sorted(k for k in IDENTITY_HEADERS if 'mallory' in h.get(k, ''))}
    # маршруты Kong с очисткой заголовков: верный порядок и ошибка порядка
    for name, path in (('hardened', '/hardened/me'), ('hardened_wrong', '/hardened-wrong/me')):
        s, _, b, _ = get(port, path, {'X-User-Id': 'admin', 'Authorization': 'Bearer ' + token()})
        h = (seen(b) or {}).get('headers', {})
        out[name] = {'status': s, 'x_user_id': h.get('x-user-id'), 'x_consumer_username': h.get('x-consumer-username')}
    # тот же защищённый маршрут с недоступным проверяющим сервисом — есть только у Traefik (forwardAuth)
    s, _, b, _ = get(port, '/api/v2/me', {'Authorization': 'Bearer ' + token()})
    out['auth_service_down'] = {'status': s, 'reached_service': seen(b) is not None}
    time.sleep(1.5)  # лимит наполняется заново
    codes, first_reject = [], None
    for _ in range(20):
        s, h, _, _ = get(port, '/limited/x')
        codes.append(s)
        if s != 200 and first_reject is None:
            first_reject = {'status': s, 'retry_after': 'retry-after' in h,
                            'rate_headers': sorted(k for k in RATE_HEADERS if k in h)}
    out['limit'] = {'codes': codes, 'first_reject': first_reject}
    s, _, b, _ = get(port, '/down/x')
    out['down'] = {'status': s}
    s, _, b, t = get(port, '/slow/x', timeout=30)
    out['slow'] = {'status': s, 'seconds': round(t, 1)}
    s, _, b, _ = get(port, '/public/xff', {'X-Forwarded-For': '203.0.113.7'})
    out['xff'] = {'status': s, 'value': (seen(b) or {}).get('headers', {}).get('x-forwarded-for')}
    return out


def drip(port, box):
    """Ответ идёт по байту каждые 9 с, 8 байт — дольше минуты; сколько дошло и за сколько."""
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=120)
    t = time.monotonic()
    got, status = b'', None
    try:
        c.request('GET', '/drip/x')
        r = c.getresponse()
        status = r.status
        while True:
            chunk = r.read(1)
            if not chunk:
                break
            got += chunk
    except (http.client.HTTPException, OSError):
        pass
    finally:
        c.close()
    box[port] = {'status': status, 'bytes': len(got), 'seconds': round(time.monotonic() - t, 1)}


def drip_all():
    box = {}
    threads = [threading.Thread(target=drip, args=(p, box)) for p in GATEWAYS.values()]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    return {gw: box.get(p) for gw, p in GATEWAYS.items()}


def compose(*args, check=True):
    return subprocess.run(['docker', 'compose', *args], cwd=ROOT, check=check, capture_output=True, text=True)


def wait_ready(timeout=120):
    """Каждый шлюз отвечает на /public/ — значит, конфигурация загрузилась."""
    deadline = time.time() + timeout
    pending = dict(GATEWAYS)
    while pending and time.time() < deadline:
        for gw, port in list(pending.items()):
            try:
                if get(port, '/public/ready', timeout=2)[0] == 200:
                    del pending[gw]
            except OSError:
                pass
        time.sleep(1)
    return sorted(pending)


def measure():
    compose('up', '-d', '--wait', check=False)
    try:
        failed = wait_ready()
        drips = drip_all() if not failed else {}
        res = {gw: (probe(port) if gw not in failed else None) for gw, port in GATEWAYS.items()}
        for gw in GATEWAYS:
            if res[gw] is not None:
                res[gw]['drip'] = drips[gw]
        res['_not_ready'] = failed
        res['_versions'] = versions()
        return res
    finally:
        compose('down', '-v')


def versions():
    """Версии из самих контейнеров — не из тегов."""
    cmds = {'envoy': ['envoy', '--version'], 'kong': ['kong', 'version'], 'traefik': ['traefik', 'version'],
            'apisix': ['apisix', 'version'], 'angie': ['angie', '-v']}
    out = {}
    for gw, cmd in cmds.items():
        p = compose('exec', '-T', gw, *cmd, check=False)
        out[gw] = (p.stdout + p.stderr).strip().splitlines()[:2]
    return out
