"""Прогон осей статьи 2 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py opaque       → одна ось, только вывод строки

Сборка — sbt в контейнере (../sbt.sh): модуль foundations сервиса и компилятор Scala из 01-intro/toolchain.
Проверки компилятора — фрагменты snippets/ против jar'ов foundations (harness/Compile.java, EXTRA_CP);
проверки при выполнении — shop.foundations.Probe. Времена компиляции помечены «~».
"""
import json
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEEP = ROOT.parent
IMAGE = 'eclipse-temurin@sha256:8c0a84ea11c8f6ed52600fc19f1040121f2a162998e9f50a5faebbbad9172dcc'
NAME = 'scala-foundations-stand'
LIMITS = ['--cpus', '2', '--memory', '2g']
PROBE = 'JDK 25.0.4.1, Scala 3.9.0; контейнер 2 CPU, 2 ГБ'
HARNESS = 'java -cp 02-foundations/out/harness'
WCONF = '-Wconf:id=E029:e'
ROUNDS = 4
CP = ('export EXTRA_CP=$(ls service/foundations/target/stage/lib/*.jar | grep -v scala-library | tr "\\n" ":"); ')


def run(argv, cwd=DEEP):
    p = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit('%s → %d\n%s%s' % (' '.join(argv), p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p.stdout


def ex(script):
    return run(['docker', 'exec', NAME, 'bash', '-c', 'set -euo pipefail; cd /work; ' + script])


def rows_of(out):
    return [json.loads(line) for line in out.splitlines() if line.startswith('{')]


def check(snippet, *flags, expect=None):
    """Исход компиляции фрагмента; expect — фрагмент текста, который обязан быть в диагностике (причина)."""
    r = rows_of(ex('%s%s Compile check scala 02-foundations/snippets/%s %s 2>/dev/null' % (CP, HARNESS, snippet, ' '.join(flags))))[0]
    return {'outcome': r['outcome'], 'flags': r['flags'], 'reason_found': (expect in r['output']) if expect else None}


def check_java(snippet, expect=None):
    """Фрагмент на Java против тех же jar (включая scala-library): действуют ли ограничения Scala из Java."""
    cp = 'export EXTRA_CP=$(ls service/foundations/target/stage/lib/*.jar | tr "\\n" ":"); '
    r = rows_of(ex('%s%s Compile check java 02-foundations/snippets/%s 2>/dev/null' % (cp, HARNESS, snippet)))[0]
    return {'outcome': r['outcome'], 'flags': r['flags'], 'reason_found': (expect in r['output']) if expect else None}


def prepare():
    run(['./sbt.sh', 'service', 'foundations/stage'])
    run(['./sbt.sh', '01-intro/toolchain', 'scalac/stage'])
    run(['python3', '02-foundations/scripts/gen_derivation.py'])
    run(['docker', 'rm', '-f', NAME])
    run(['docker', 'run', '-d', '--name', NAME, *LIMITS, '-v', '%s:/work' % DEEP, IMAGE, 'sleep', 'infinity'])
    ex('rm -rf 02-foundations/out/harness && mkdir -p 02-foundations/out/harness '
       '&& javac -d 02-foundations/out/harness 02-foundations/harness/Compile.java')
    out = ex("java -Xmx1g -cp 'service/foundations/target/stage/lib/*' shop.foundations.Probe")
    return {r['probe']: r for r in rows_of(out)}


def errored(c):
    return c['outcome'] == 'error' and c['reason_found'] is not False


def typestate(probe):
    p = probe['typestate']
    c = {'illegal_ship': check('TypedIllegalShip.scala', expect='Required: shop.foundations.Typed.Order[shop.foundations.Typed.Paid]'),
         'forge_new': check('TypedForge.scala', expect='constructor Order cannot be accessed'),
         'forge_copy': check('TypedCopyForge.scala', expect='value copy is not a member of shop.foundations.Typed.Order'),
         'forge_mirror': check('TypedMirrorForge.scala', expect='No given instance of type scala.deriving.Mirror.ProductOf'),
         'leaky_mirror': check('LeakyMirrorForge.scala'),
         'restore_outside': check('RestoreOutside.scala', expect='method fromRow cannot be accessed'),
         'repo_parse': check('RepositoryForge.scala', expect='method parse cannot be accessed'),
         'repo_put_raw': check('RepositoryPutRaw.scala', expect='method putRaw cannot be accessed'),
         'repo_public': check('RepositoryPublic.scala'),
         'java_forge': check_java('JavaForge.java'),
         'wrapper_mirror': check('AnyOrderMirrorForge.scala'),
         'box_mirror': check('BoxMirrorForge.scala'),
         'legal': check('TypedLegal.scala'),
         'persist_default': check('PersistMissing.scala', expect='match may not be exhaustive'),
         'persist_wconf': check('PersistMissing.scala', WCONF, expect='Pattern Match Exhaustivity Error')}
    rejection = 'Left(command Ship is not allowed in state Created)'
    return {'actual': {'illegal_transition_rejected': errored(c['illegal_ship']),
                       'forge_by_new_rejected': errored(c['forge_new']),
                       'forge_by_copy_rejected': errored(c['forge_copy']),
                       'forge_by_mirror_rejected': errored(c['forge_mirror']),
                       'case_class_mirror_forge_compiles': c['leaky_mirror']['outcome'] == 'ok',
                       'restore_outside_rejected': errored(c['restore_outside']),
                       'unknown_state_rejected': p['unknown_state'] == 'Left(unknown order state Refunded)',
                       'repository_row_forge_rejected': errored(c['repo_parse']) and errored(c['repo_put_raw']),
                       'repository_public_path_compiles': c['repo_public']['outcome'] == 'ok',
                       'missing_id_rejected': p['missing_id'] == 'Left(no order 42)',
                       'java_bypasses_scala_access': c['java_forge']['outcome'] == 'ok',
                       'wrapper_mirror_forge_compiles': c['wrapper_mirror']['outcome'] == c['box_mirror']['outcome'] == 'ok',
                       'honest_save_accepted': p['honest_save'] == 'Right(())',
                       'forged_wrapper_rejected_at_runtime': p['forged_save'] == 'Left(command Save as Paid is not allowed in state Created)'
                                                             and p['forged_ship'] == p['box_ship'] == 'Left(command Ship is not allowed in state Created)',
                       'forged_handle_reports_actual_state': p['forged_handle'] == 'Left(command Reserve is not allowed in state Created)',
                       'legal_path_compiles': c['legal']['outcome'] == 'ok',
                       'untyped_rejects_at_runtime': p['untyped'] == rejection,
                       'boundary_rejects_at_runtime_same': p['boundary'] == p['untyped'],
                       'persist_missing_warns_default': c['persist_default']['outcome'] == 'warning' and c['persist_default']['reason_found'],
                       'persist_missing_fails_wconf': errored(c['persist_wconf']),
                       'state_erased': p['same_runtime_class'],
                       'typed_walk_json_matches': p['typed_walk_json_matches']},
            'compile': c, 'runtime': {k: p[k] for k in ('untyped', 'boundary', 'unknown_state', 'missing_id', 'honest_save', 'forged_save', 'forged_ship', 'box_ship', 'forged_handle', 'runtime_class')}}


def opaque(probe):
    a = probe['allocation']
    c = {'mixed': check('OpaqueMix.scala', expect='Type Mismatch Error'),
         'alias_mixed': check('AliasMix.scala'),
         'hidden': check('OpaqueHidesMethods.scala', expect='value length is not a member of shop.foundations.Ids.Sku'),
         'correct': check('OpaqueComplete.scala')}
    lists = [a[k] for k in ('list_long', 'list_opaque', 'list_case_class', 'list_value_class')]
    return {'actual': {'mixed_args_rejected': errored(c['mixed']),
                       'alias_mixed_args_silent': c['alias_mixed']['outcome'] == 'ok',
                       'string_methods_hidden': errored(c['hidden']),
                       'correct_call_compiles': c['correct']['outcome'] == 'ok',
                       'array_opaque_is_primitive': a['array_classes']['opaque'] == 'long[]',
                       'array_opaque_8_bytes': a['array_opaque'] == a['array_long'] == 8.0,
                       'array_wrappers_28_bytes': a['array_case_class'] == a['array_value_class'] == 28.0,
                       'value_class_boxed_in_array': a['array_classes']['value_class'] == 'CentsVal[]',
                       'list_all_equal': len(set(lists)) == 1,
                       'array_sku_is_string_array': a['array_classes']['sku'] == 'String[]' and a['array_sku'] == a['array_string'],
                       'list_sku_saves_wrapper': a['list_sku'] == a['list_string'] < a['list_sku_box']},
            'compile': c, 'allocation': {k: v for k, v in a.items() if k != 'probe'}}


def parses(text, customer):
    try:
        return json.loads(text)['customer'] == customer
    except ValueError:
        return False


def derivation(probe):
    c = {'missing': check('DeriveMissing.scala', expect='No given instance of type shop.foundations.Encoder[java.time.LocalDate]'),
         'ambiguous': check('GivenAmbiguous.scala', expect='Ambiguous given instances'),
         'complete': check('DeriveComplete.scala')}
    runs = {'derived': [], 'manual': []}
    sizes = {}
    order = ['derived', 'manual']
    for r in range(ROUNDS):
        for v in (order if r % 2 == 0 else order[::-1]):
            src = '02-foundations/out/gen/%s/Records.scala' % v
            cold = ex('%st0=$(date +%%s%%N); %s Compile build scala /tmp/cold-%s %s >/dev/null 2>&1; t1=$(date +%%s%%N); '
                      'echo "{\\"cold_process_ms\\": $(( (t1-t0)/1000000 ))}"' % (CP, HARNESS, v, src))
            bench = rows_of(ex('%s%s Compile bench scala %s 2>/dev/null' % (CP, HARNESS, src)))[0]
            runs[v].append({**rows_of(cold)[0], **bench, 'round': r})
        if r == 0:
            for v in order:
                b = rows_of(ex('%s%s Compile build scala /tmp/size-%s 02-foundations/out/gen/%s/Records.scala 2>/dev/null' % (CP, HARNESS, v, v)))[0]
                sizes[v] = {k: b[k] for k in ('class_files', 'class_bytes', 'class_majors')}
    med = {v: {f: statistics.median(x[f] for x in rs) for f in ('cold_process_ms', 'first_ms', 'stable_ms')} for v, rs in runs.items()}
    d, m = med['derived'], med['manual']
    pd = probe['derivation']
    return {'actual': {'derived_matches_handwritten': pd['matches_handwritten'],
                       'manual_given_matches_derived': pd['manual_line'] == pd['derived_line'],
                       'derived_escapes_special': parses(pd['tricky_derived'], pd['tricky_customer']),
                       'handwritten_breaks_on_special': not parses(pd['tricky_handwritten'], pd['tricky_customer']),
                       'missing_instance_rejected': errored(c['missing']),
                       'ambiguous_given_rejected': errored(c['ambiguous']),
                       'complete_instances_compile': c['complete']['outcome'] == 'ok',
                       'all_stable': all(x['stop'] == 'stable' for rs in runs.values() for x in rs),
                       'measured_runs_ok': all(x['measured_ok'] == 15 for rs in runs.values() for x in rs),
                       'derived_slower_cold_under_1_5x': m['cold_process_ms'] < d['cold_process_ms'] < 1.5 * m['cold_process_ms'],
                       'derived_slower_warm_under_1_5x': m['stable_ms'] < d['stable_ms'] < 1.5 * m['stable_ms'],
                       'derived_bytecode_larger_under_1_5x': sizes['manual']['class_bytes'] < sizes['derived']['class_bytes'] < 1.5 * sizes['manual']['class_bytes']},
            'compile': c, 'records': 100, 'fields': 6, 'rounds': ROUNDS, 'bytecode': sizes,
            'sample_json': pd['sample'], 'tricky': {k: pd[k] for k in ('tricky_customer', 'tricky_derived', 'tricky_handwritten')},
            'median~': med, 'runs~': runs}


AXES = {'typestate': typestate, 'opaque': opaque, 'derivation': derivation}


def row(key, data):
    a = data['actual']
    return {'kind': 'checks', 'variant': key, 'probe': PROBE, 'cmd': 'python3 scripts/run-checks.py ' + key,
            'actual': a, 'outcome': 'match' if all(a.values()) else 'mismatch', 'detail': describe(key, a),
            **{k: v for k, v in data.items() if k != 'actual'}}


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    if only and only not in AXES:
        raise SystemExit(__doc__)
    try:
        probe = prepare()
        out = [row(k, fn(probe)) for k, fn in AXES.items() if only in (None, k)]
    finally:
        subprocess.run(['docker', 'rm', '-f', NAME], stdin=subprocess.DEVNULL, capture_output=True)
    for r in out:
        print(json.dumps({k: r[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False))
    if only is None:
        (ROOT / 'fixtures').mkdir(exist_ok=True)
        (ROOT / 'fixtures/checks.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in out) + 'COMPLETE\n')


if __name__ == '__main__':
    main()
