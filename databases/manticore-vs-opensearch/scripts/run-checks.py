"""Прогон осей статьи → fixtures/checks.jsonl.

    python3 scripts/run-checks.py            → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py latency    → одна ось, только вывод строки (пробы идут все)

Manticore 29.0.2 и OpenSearch 3.5.0 по очереди на одном реальном корпусе. Времена и память помечены «~».
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stand'))
from details import describe  # noqa: E402
import probe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BASICS = ('highlight', 'fuzzy', 'phrase_slop', 'range_filter', 'terms_agg')


def classify(w):
    if re.search('[a-z]', w) and re.search('[а-яё]', w):
        return 'смешанные'
    if re.search(r'[^\wа-яё]', w):
        return 'со знаками'
    if '_' in w:
        return 'подчёркивание'
    if re.search(r'\d', w):
        return 'с цифрами'
    return 'латиница' if re.fullmatch('[a-z]+', w) else 'кириллица'


def same(a, b):
    return [w for w in a if a[w] == b[w]], [w for w in a if a[w] != b[w]]


def comparability(r):
    o, m = r['opensearch'], r['manticore']
    eq, ne = same(o['default'], m['default'])
    req, rne = same(o['reconciled'], m['reconciled'])
    total = len(o['default'])
    classes = {}
    for w in ne:
        classes[classify(w)] = classes.get(classify(w), 0) + 1
    size = lambda d, w: len(d[w])
    return {'actual': {'default_share_in_range': 0.85 <= len(eq) / total <= 0.97,
                       'stop_list_differs': size(o['default'], 'это') > 0 and size(m['default'], 'это') == 0,
                       'tokenizer_differs': size(m['default'], 'go.mod') > size(o['default'], 'go.mod'),
                       'stopwords_after_stemming': size(o['default'], 'пода') > 0 and m['word_pod']['default'] == 0,
                       'unstemmed_recovers_word': m['word_pod']['unstemmed'] > 0,
                       'reconciled_above_99': len(req) / total > 0.99},
            'documents': len(probe.e.sentences()), 'vocabulary': total, 'default_same': len(eq), 'reconciled_same': len(req),
            'default_classes': classes, 'reconciled_differs': len(rne), 'lucene_stop': o['stop_count'],
            'examples': {w: [size(o['default'], w), size(m['default'], w)] for w in ('это', 'всё', 'go.mod', '3.5.0', 'пода')},
            'word_pod': dict(m['word_pod'], opensearch=size(o['default'], 'пода')),
            'residual': {w: [size(o['reconciled'], w), size(m['reconciled'], w)] for w in ('всё', 'неё') if w in rne}}


def morphology(r):
    ref, m = r['opensearch']['morph'], r['manticore']['morph']
    n = lambda v, q: len(m[v][q])
    diff = {v: [q for q in ref if ref[q] != m[v][q]] for v in m}
    return {'actual': {'plain_finds_less': n('plain', 'поиск') < len(ref['поиск']),
                       'libstemmer_stop_matches_reference': diff['libstem_stop'] == [],
                       'without_stop_loses_query': n('libstem', 'для базы данных') < len(ref['для базы данных']),
                       'stem_differs_from_libstemmer': diff['stem'] == ['ребёнок'],
                       'lemma_links_child_children': m['lemma']['ребёнок'] == m['lemma']['дети'] and n('lemma', 'ребёнок') > len(ref['ребёнок']),
                       'lemma_loses_people': n('lemma', 'люди') == 0 and len(ref['люди']) > 0,
                       'default_operator_is_or': r['manticore']['morph_or'] > n('libstem_stop', 'поиск сервера')},
            'queries': len(ref), 'differs': {v: len(d) for v, d in diff.items()},
            'counts': {q: [len(ref[q]), n('plain', q), n('stem', q), n('libstem_stop', q), n('lemma', q)]
                       for q in ('базы', 'ребёнок', 'дети', 'люди', 'для базы данных')},
            'or_and': [r['manticore']['morph_or'], n('libstem_stop', 'поиск сервера')]}


def overlap(a, b):
    pairs = [(set(x), set(y)) for x, y in zip(a, b) if x and y]
    return sum(len(x & y) / max(len(x), len(y)) for x, y in pairs) / len(pairs)


SIMPLE = ('rare', 'frequent', 'two_words', 'phrase', 'sorted')


def latency(r):
    o, m = r['opensearch'], r['manticore']
    med = lambda d, c: d[c]['50']
    ratio = {c: max(med(o['single'], c), med(m['single'], c)) / min(med(o['single'], c), med(m['single'], c)) for c in SIMPLE}
    ex, rk = o['exact_total'], m['ranker_abab']
    warm = lambda d: {c: [v['medians'][0], v['medians'][-1], len(v['medians']), v['stable']] for c, v in d['warmup'].items()}
    tb, to = m['top10_big'], o['top10_big']
    big = {name: {c: round(overlap(to[c], tb[name][c]), 2) for c in to} for name in tb}
    bf = m['bm25f_abab']
    return {'actual': {'one_segment_both': o['segments'] == 1 and m['segments'] == 1,
                       'counts_match_all_queries': o['counts'] == m['counts'],
                       'opensearch_warms_up': o['warmup']['rare']['medians'][0] >= 1.5 * o['warmup']['rare']['medians'][-1],
                       'manticore_warms_less': o['warmup']['rare']['medians'][0] / o['warmup']['rare']['medians'][-1]
                       > m['warmup']['rare']['medians'][0] / m['warmup']['rare']['medians'][-1],
                       'simple_classes_within_factor_3': max(ratio.values()) < 3,
                       'manticore_faster_on_rare': med(m['single'], 'rare') < med(o['single'], 'rare'),
                       'opensearch_faster_on_frequent': med(o['single'], 'frequent') < med(m['single'], 'frequent'),
                       'simple_p95_under_10ms': all(d[c]['95'] < 10 for d in (o['single'], m['single']) for c in SIMPLE),
                       'opensearch_faster_on_or_five': med(m['single'], 'or_five') >= 2 * med(o['single'], 'or_five'),
                       'bm25_speeds_or_five': rk['or_five']['b']['50'] < 0.8 * rk['or_five']['a']['50'],
                       'exact_count_costs_on_or_five': ex['or_five']['b']['50'] > ex['or_five']['a']['50'],
                       'no_errors_in_timing': all(d['errors'] == 0 for d in (o, o['exact'], o['small_heap'], m, m['bm25'], m['bm25f']))
                       and all(v['errors'] == 0 for v in list(ex.values()) + list(rk.values()) + list(bf.values())),
                       'bm25f_closer_on_big_frequent': big['bm25f']['frequent'] > big['default']['frequent'],
                       'bm25f_costs_on_frequent': bf['frequent']['b']['50'] > bf['frequent']['a']['50'],
                       'manticore_totals_exact': set(m['relations']) == {'eq'},
                       'comparable_opensearch_faster_on_frequent': med(m['bm25f']['single'], 'frequent') >= 2 * med(o['exact']['single'], 'frequent'),
                       'comparable_others_within_factor_2': max(max(med(o['exact']['single'], c), med(m['bm25f']['single'], c))
                                                                / min(med(o['exact']['single'], c), med(m['bm25f']['single'], c))
                                                                for c in ('rare', 'two_words', 'phrase', 'sorted', 'facet')) < 2,
                       'comparable_or_five_opensearch_faster': med(o['exact']['single'], 'or_five') < med(m['bm25f']['single'], 'or_five')},
            'documents': probe.BIG, 'queries_per_class': probe.CLASS_SIZE,
            'found_total': {c: sum(v) for c, v in o['counts'].items()},
            'rare_over_10000': sum(1 for x in o['counts']['rare'] if x > 10000),
            'errors': {'opensearch': o['errors'] + o['exact']['errors'], 'manticore': m['errors'] + m['bm25']['errors'] + m['bm25f']['errors']},
            'comparable~': {'opensearch_exact_count': o['exact']['single'], 'manticore_bm25f': m['bm25f']['single']},
            'single~': {'opensearch': o['single'], 'manticore': m['single'], 'manticore_bm25': m['bm25']['single'],
                        'opensearch_small_heap': o['small_heap']['single']},
            'clients8~': {'opensearch': o['clients8'], 'manticore': m['clients8'], 'manticore_bm25': m['bm25']['clients8'],
                          'opensearch_small_heap': o['small_heap']['clients8']},
            'floor~': {'opensearch': o['floor'], 'manticore': m['floor']}, 'warmup~': {'opensearch': warm(o), 'manticore': warm(m)},
            'exact_total_abab~': ex, 'ranker_abab~': rk, 'bm25f_abab~': bf, 'top10_big~': big,
            'not_stable~': {k: sorted(c for c, v in d['warmup'].items() if not v['stable'])
                           for k, d in (('opensearch', o), ('opensearch_exact', o['exact']), ('manticore', m), ('manticore_bm25f', m['bm25f']))}}


def ranking(r):
    o, m = r['opensearch']['ranking'], r['manticore']['ranking']
    ids = {c: {x: v['ids'] for x, v in o[c].items()} for c in o}
    many = {c: [x for x, v in o[c].items() if v['total'] > 10] for c in o}
    share = {name: {c: round(overlap([ids[c][x] for x in ids[c]], [m[name][c][x] for x in ids[c]]), 2) for c in o} for name in m}
    sub = {name: {c: round(overlap([ids[c][x] for x in many[c]], [m[name][c][x] for x in many[c]]), 2) if many[c] else None for c in o}
           for name in m}
    first = {name: {c: round(sum(1 for x in many[c] if ids[c][x][:1] == m[name][c][x][:1]) / len(many[c]), 2) if many[c] else None
                    for c in o} for name in m}
    return {'actual': {'default_frequent_low': share['default']['frequent'] < 0.5,
                       'bm25_no_closer': abs(share['bm25']['frequent'] - share['default']['frequent']) < 0.1,
                       'bm25f_frequent_high': share['bm25f']['frequent'] > 0.7,
                       'bm25f_closer_everywhere': all(share['bm25f'][c] >= share['default'][c] for c in o),
                       'phrase_same_order_of_set': share['bm25f']['phrase'] > 0.95,
                       'phrase_mostly_fit_top10': len(many['phrase']) < len(o['phrase']) / 2,
                       'bm25f_top1_better_on_frequent': first['bm25f']['frequent'] > first['default']['frequent']},
            'share~': share, 'over_10~': sub, 'first~': first, 'over_10_queries': {c: len(v) for c, v in many.items()},
            'queries_per_class': probe.CLASS_SIZE}


def resources(r):
    o, m = r['opensearch'], r['manticore']
    near = lambda a, b: max(a, b) / min(a, b) < 10
    return {'actual': {'manticore_idle_lower': m['idle_mib'] < o['idle_mib'],
                       'manticore_lower_than_small_heap': m['idle_mib'] < o['small_heap']['idle_mib'],
                       'small_heap_answers': o['small_heap']['errors'] == 0 and sorted(o['small_heap']['single']) == sorted(o['single']),
                       'manticore_load_memory_lower': m['query_peak_mib'] < o['query_peak_mib'],
                       'disk_same_order': near(m['disk_mib'], o['disk_mib']),
                       'load_same_order': near(m['load_seconds'], o['load_seconds'])},
            'memory~': {'opensearch_2g': [round(o['idle_mib']), round(o['query_peak_mib'])],
                        'opensearch_512m': [round(o['small_heap']['idle_mib']), round(o['small_heap']['query_peak_mib'])],
                        'manticore': [round(m['idle_mib']), round(m['query_peak_mib'])]},
            'build~': {k: {'load_s': round(d['load_seconds']), 'merge_s': round(d['merge_seconds']), 'peak_mib': round(d['load_peak_mib']),
                           'disk_mib': d['disk_mib'], 'restart_s': round(d['restart_seconds'])} for k, d in (('opensearch', o), ('manticore', m))},
            'images_mib': {k.split('/')[1].split('@')[0].split(':')[0]: v for k, v in r['images'].items()}}


def query_model(r):
    o, m = r['opensearch']['query_model'], r['manticore']['query_model']
    c, es, my = m['cases'], m['es'], m['mysql']
    return {'actual': {'mysql_matches_http': my['rc'] == 0 and my['ids'] == my['http_ids'] and bool(my['ids']),
                       'both_have_basics': all(o[k] and c[k] for k in BASICS),
                       'json_lacks_nested_and_sub_agg': o['nested_docs'] and o['sub_agg'] and not c['nested_docs'] and not c['sub_agg'],
                       'sql_covers_both': c['nested_via_any'] and c['group_by_avg'] == {'db': 10.0, 'search': 25.0} and o['sub_agg'],
                       'es_compat_partial': es['bulk']['ok'] and es['search']['ok'] and es['put_mapping']['ok'] and not es['nested_mapping']['ok']},
            'opensearch': o, 'manticore': c, 'es': {k: v['ok'] for k, v in es.items()},
            'listings~': {my['cmd']: my['lines']}}


def durability(r):
    o, m = r['opensearch']['durability'], r['manticore']['durability']
    return {'actual': {'opensearch_keeps_acked': o['lost_count'] == 0 and o['acked'] >= 300,
                       'manticore_keeps_acked': m['lost_count'] == 0 and m['acked'] >= 300,
                       'writes_were_interrupted': o['interrupted'] and m['interrupted']},
            'acked~': {'opensearch': o['acked'], 'manticore': m['acked']}, 'lost': {'opensearch': o['lost_count'], 'manticore': m['lost_count']}}


AXES = {'comparability': comparability, 'morphology': morphology, 'ranking': ranking, 'latency': latency, 'resources': resources,
        'query_model': query_model, 'durability': durability}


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
    (ROOT / 'out').mkdir(exist_ok=True)
    (ROOT / 'out/raw.json').write_text(json.dumps(results, ensure_ascii=False))
    rows = []
    for key in names:
        value = AXES[key](results)
        actual = value.pop('actual')
        row = {'kind': 'checks', 'variant': key, 'probe': 'Manticore 29.0.2 и OpenSearch 3.5.0, один реальный корпус',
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
