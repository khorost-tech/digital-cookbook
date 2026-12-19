"""Прогон осей статьи 7 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py shuffle      → одна ось, только вывод строки

Сборка — sbt в контейнере (../sbt.sh): модуль spark сервиса (Spark 4.2.0, Scala 2.13.18) и проект scala3/ (Scala 3.9.0
и 3.7.4). Данные — shop.spark.Gen в out/data, заново в каждом прогоне. Каждая проба — своя JVM (или процесс Python)
в контейнере scala-spark-probe: 4 CPU, 6 ГБ, local[4]; контейнер удаляется по литеральному имени, в том числе
по таймауту. PySpark — образ из Dockerfile.pyspark. Времена и доли задач, меняющиеся от запуска к запуску, — «~».
"""
import functools
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEEP = ROOT.parent
BUILD_IMAGE = 'scala-stand-build:local'
PY_IMAGE = 'scala-pyspark:local'
PROBE_CONTAINER = 'scala-spark-probe'
CONTAINERS = [PROBE_CONTAINER]
PROBE = 'JDK 25.0.4.1, Spark 4.2.0 (Scala 2.13.18; PySpark на Python 3.13.13); local[4], пробы — 4 CPU, 6 ГБ'
ROWS = 4_000_000
ROUNDS = 4
HANG_TIMEOUT = 90
DUMP_TIMEOUT = 20
REMOVE_TIMEOUT = 30
CLIENT_TIMEOUT = 15
SCALA_VARIANTS = ['dataframe', 'udf', 'rdd', 'dataset']
PY_VARIANTS = ['dataframe', 'udf_pickle', 'udf_pandas']


def run(argv, cwd=DEEP, check=True):
    p = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if check and p.returncode:
        raise SystemExit('%s → %d\n%s%s' % (' '.join(argv), p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p


def remove(*names):
    """Удаляет контейнеры стенда. Отсутствие контейнера — норма; любая другая ошибка или таймаут docker rm — сбой стенда."""
    for n in names:
        assert n in CONTAINERS
        try:
            p = subprocess.run(['docker', 'rm', '-f', n], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                               timeout=REMOVE_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise SystemExit('docker rm -f %s: не уложился в %d с — контейнер может остаться' % (n, REMOVE_TIMEOUT))
        if p.returncode and 'No such container' not in p.stderr:
            raise SystemExit('docker rm -f %s → %d: %s — контейнер может остаться' % (n, p.returncode, p.stderr.strip()))


# Дамп потоков JVM драйвера внутри контейнера пробы — снимается при таймауте, до удаления контейнера. JVM драйвера
# выбирается по отдельному аргументу org.apache.spark.deploy.SparkSubmit в /proc/<pid>/cmdline, без внешних процессов:
# у самого bash -c этот текст лишь часть единственного аргумента-скрипта, и под отбор он не попадает.
DUMP = ('for p in /proc/[0-9]*; do mapfile -d "" -t a < $p/cmdline 2>/dev/null || continue; '
        'for x in "${a[@]}"; do if [ "$x" = org.apache.spark.deploy.SparkSubmit ]; then jcmd ${p#/proc/} Thread.print; break; fi; done; done')


def container(image, cmd, timeout=None, dump_on_timeout=False):
    """Проба в контейнере; (stdout, stderr, завершилась ли до таймаута, код выхода, дамп потоков при таймауте).

    После таймаута пробы у каждого шага свой короткий таймаут: дамп — DUMP_TIMEOUT, удаление контейнера — в finally,
    ожидание клиента docker run — CLIENT_TIMEOUT, затем он убивается. Дамп, не уложившийся в срок, пуст — признак
    зависания тогда не выполняется.
    """
    remove(PROBE_CONTAINER)
    p = subprocess.Popen(['docker', 'run', '--rm', '--name', PROBE_CONTAINER, '--cpus', '4', '--memory', '6g',
                          '-v', '%s:/work' % DEEP, '-w', '/work', image, 'bash', '-c', cmd],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        out, err = p.communicate(timeout=timeout)
        return out, err, True, p.returncode, ''
    except subprocess.TimeoutExpired:
        dump = ''
        try:
            if dump_on_timeout:
                dump = subprocess.run(['docker', 'exec', PROBE_CONTAINER, 'bash', '-c', DUMP], stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, timeout=DUMP_TIMEOUT).stdout
        except subprocess.TimeoutExpired:
            dump = ''
        finally:
            remove(PROBE_CONTAINER)
        try:
            out, err = p.communicate(timeout=CLIENT_TIMEOUT)
        except subprocess.TimeoutExpired:
            p.kill()
            out, err = p.communicate()
        return out, err, False, p.returncode, dump
    finally:
        if p.poll() is None:
            p.kill()
            p.communicate()


def rows_of(out):
    return [json.loads(line) for line in out.splitlines() if line.startswith('{')]


def java(lib, main, *args):
    out, err, _, _, _ = container(BUILD_IMAGE, "java -Xmx4g $(cat 07-spark/jvm-opts) -cp '%s/*' %s %s" % (lib, main, ' '.join(args)))
    return rows_of(out), err


def spark(main, *args):
    rows, err = java('service/spark/target/stage/lib', main, *args)
    if not rows:
        raise SystemExit('%s %s: нет строки результата\n%s' % (main, ' '.join(args), err[-2000:]))
    return rows[0]


def python(script, *args, timeout=None, dump_on_timeout=False):
    out, _, done, rc, dump = container(PY_IMAGE, 'python3 -u 07-spark/py/%s %s' % (script, ' '.join(args)), timeout, dump_on_timeout)
    return rows_of(out), done, rc, dump


def prepare():
    run(['./sbt.sh', 'service', 'spark/stage'])
    run(['./sbt.sh', '07-spark/scala3', 'frames/stage', 'frames37/stage', 'encoders37/stage'])
    run(['docker', 'build', '-q', '-t', PY_IMAGE, '-f', '07-spark/Dockerfile.pyspark', '07-spark'])
    gen = spark('shop.spark.Gen')
    if gen != {'probe': 'gen', 'orders': ROWS, 'skewed': ROWS}:
        raise SystemExit('данные: %r' % gen)


def laziness():
    r = spark('shop.spark.Probe', 'laziness')
    return {'actual': {'parquet_read_launches_job': r['parquet_read_jobs'] >= 1,
                       'transformations_lazy': r['jobs_after_transformations'] == 0,
                       'action_runs_jobs': r['jobs_after_collect'] >= 1 and r['result_rows'] == 10,
                       'typo_fails_at_analysis_without_job': r['typo_failed'] is True and r['typo_jobs'] == 0
                                                             and r['typo_condition'] == 'UNRESOLVED_COLUMN.WITH_SUGGESTION',
                       'csv_infer_schema_costs_jobs': r['csv_infer_schema_jobs'] > r['csv_header_only_jobs'] > r['csv_explicit_schema_jobs'] == 0},
            **{k: v for k, v in r.items() if k != 'probe'}}


def catalyst():
    r = spark('shop.spark.Probe', 'catalyst')
    return {'actual': {'frame_filter_pushed_and_pruned': 'EqualTo(country,DE)' in r['frame_pushed'] and r['frame_read_columns'] == 2,
                       'typed_lambda_not_pushed_reads_all': r['typed_pushed'] == '' and r['typed_read_columns'] == 6,
                       'udf_not_pushed_but_pruned': r['udf_pushed'] == '' and r['udf_read_columns'] == 2,
                       'same_result': r['same_result'] is True},
            **{k: v for k, v in r.items() if k != 'probe'}}


def shuffle():
    r = spark('shop.spark.Probe', 'shuffle')
    shares = ('group_max_share', 'join_max_share', 'salted_max_share', 'aqe_off_max_share', 'aqe_on_max_share', 'aqe_on_tasks',
              'hot_key_salt_min', 'hot_key_salt_max')
    return {'actual': {'partial_aggregation_hides_skew': r['group_max_share'] < 0.15,
                       'skewed_join_one_task': r['join_max_share'] >= 0.4,
                       'salting_spreads_join': r['salted_max_share'] < 0.3,
                       'hot_key_spread_over_16_salts': r['hot_key_salts'] == 16 and r['hot_key_salt_max'] < 1.1 * r['hot_key_salt_min'],
                       'modulo_salt_lopsided': r['hot_key_mod_values'] == 16 and r['hot_key_mod_heavy'] == 8
                                               and r['hot_key_mod_light_max'] * 1000 < r['hot_key_mod_heavy_min'],
                       'aqe_splits_skewed_join': r['aqe_on_split'] is True and r['aqe_off_split'] is False
                                                 and r['aqe_on_max_share'] * 2 < r['aqe_off_max_share'],
                       'same_result': r['same_result'] is True and r['orders_joined'] == ROWS,
                       'aqe_coalesces_partitions': r['reduce_tasks_aqe_off'] == 200 and r['reduce_tasks_aqe_on'] < 200},
            **{k: v for k, v in r.items() if k != 'probe' and k not in shares},
            **{k + '~': r[k] for k in shares}}


def joins():
    r = spark('shop.spark.Probe', 'joins')
    return {'actual': {'broadcast_by_default': r['default_broadcast_hash_join'] is True and r['default_shuffles'] == 1 and r['default_broadcasts'] == 1,
                       'sort_merge_without_broadcast': r['disabled_sort_merge_join'] is True and r['disabled_shuffles'] == 3
                                                       and r['disabled_broadcasts'] == 0,
                       'broadcast_shuffles_100x_less': r['disabled_shuffle_bytes'] >= 100 * r['default_shuffle_bytes'],
                       'same_count': r['same_count'] is True and r['orders_joined'] == ROWS},
            **{k: v for k, v in r.items() if k != 'probe' and not k.endswith('_bytes')},
            **{k + '~': r[k] for k in ('default_shuffle_bytes', 'disabled_shuffle_bytes')}}


def cache():
    r = spark('shop.spark.Probe', 'cache')
    # Для каждого из двух действий: [строк от скана Parquet в плане действия, строк от скана Parquet в плане кеша (накопительно)].
    return {'actual': {'plain_scans_parquet_each_action': r['plain_scans'] == [[ROWS, 0], [ROWS, 0]],
                       'cache_scans_parquet_once': r['cached_scans'] == [[0, ROWS], [0, ROWS]],
                       'same_result': r['same_result'] is True},
            'rows': r['rows'], 'plain_scans': r['plain_scans'], 'cached_scans': r['cached_scans'],
            'records_read_plain~': r['records_read_plain'], 'records_read_cached~': r['records_read_cached']}


def formats():
    r = spark('shop.spark.Probe', 'formats')
    cols = r['parquet_column_bytes']
    return {'actual': {'parquet_half_of_csv': 2 * r['parquet_bytes'] < r['csv_bytes'],
                       'qty_column_under_5_percent': cols['qty'] < 0.05 * sum(cols.values()),
                       'csv_reads_whole_file': r['csv_one_column_bytes_read'] >= 0.95 * r['csv_bytes'],
                       'same_sum': r['same_sum'] is True},
            **{k: v for k, v in r.items() if k != 'probe'}}


def abba(variants, measure):
    runs = {v: [] for v in variants}
    for rnd in range(ROUNDS):
        for v in (variants if rnd % 2 == 0 else variants[::-1]):
            runs[v].append({**measure(v), 'round': rnd})
    return runs, {k: statistics.median(x['ms'] for x in v) for k, v in runs.items()}


@functools.cache
def scala_timing():
    return abba(SCALA_VARIANTS, lambda v: spark('shop.spark.Timing', v))


def apis():
    runs, med = scala_timing()
    all_runs = [x for v in runs.values() for x in v]
    return {'actual': {'all_stable': all(x['stop'] == 'stable' for x in all_runs),
                       'all_full_work': all(x['full_work'] is True for x in all_runs),
                       'same_result_by_country': len({json.dumps(x['reference']) for x in all_runs}) == 1,
                       'scala_udf_close_to_dataframe': med['udf'] < 1.3 * med['dataframe'] and med['dataframe'] < 1.3 * med['udf'],
                       'rdd_1_5x_dataframe': med['rdd'] >= 1.5 * med['dataframe'],
                       'dataset_2x_dataframe': med['dataset'] >= 2 * med['dataframe']},
            'rounds': ROUNDS, 'median~': med, 'runs~': runs}


def pyspark():
    def measure(v):
        rows, done, rc, _ = python('timing.py', v)
        if not rows:
            raise SystemExit('pyspark %s: нет строки результата' % v)
        return rows[0]
    runs, med = abba(PY_VARIANTS, measure)
    scala_runs, scala = scala_timing()
    all_runs = [x for v in runs.values() for x in v]
    references = {json.dumps(x['reference']) for x in all_runs} | {json.dumps(x['reference']) for v in scala_runs.values() for x in v}
    return {'actual': {'all_stable': all(x['stop'] == 'stable' for x in all_runs),
                       'all_full_work': all(x['full_work'] is True for x in all_runs),
                       'same_result_by_country_as_scala': len(references) == 1,
                       'pyspark_dataframe_close_to_scala': 0.7 * scala['dataframe'] <= med['dataframe'] <= 1.3 * scala['dataframe'],
                       'pickle_udf_5x_scala_udf': med['udf_pickle'] >= 5 * scala['udf'],
                       'pandas_udf_faster_than_pickle': med['udf_pandas'] < med['udf_pickle'],
                       'pandas_udf_2x_scala_udf': med['udf_pandas'] >= 2 * scala['udf']},
            'rounds': ROUNDS, 'median~': med, 'scala_median~': scala, 'runs~': runs}


def waiting_blocks(dump):
    """Потоки-исполнители, которые в дампе ждут чтения ответа процесса Python в Arrow-исполнителе UDF."""
    return [b for b in dump.split('\n\n') if b.lstrip().startswith('"Executor task launch worker')
            and 'BasePythonRunner$ReaderInputStream.read' in b and 'PythonArrowOutput' in b]


def stack_frames(block):
    """Кадры стека потока — строки «at …», без заголовка с номерами потока и адресов блокировок;
    адрес сгенерированного класса лямбды (Lambda/0x…) меняется от запуска к запуску и заменяется на 0x…"""
    return [re.sub(r'/0x[0-9a-f]+', '/0x…', l.strip()) for l in block.splitlines() if l.strip().startswith('at ')]


def python_udf_paths():
    rows_v, done_v, _, dump = python('arrow_hang.py', 'vectorized', timeout=HANG_TIMEOUT, dump_on_timeout=True)
    rows_r, done_r, rc_r, _ = python('arrow_hang.py', 'rows', timeout=HANG_TIMEOUT)
    stage = lambda rows, s: next((x for x in rows if x['stage'] == s), None)
    types = stage(rows_r, 'types') or {}
    completed = stage(rows_r, 'completed') or {}
    plan_v, plan_r = stage(rows_v, 'plan') or {}, stage(rows_r, 'plan') or {}
    blocks = waiting_blocks(dump)
    waiting = len(blocks)
    return {'actual': {'udf_path_set_at_creation': types.get('arrow_default') == 'true'
                                                   and types.get('before_session') == [100, ['BatchEvalPython']]
                                                   and types.get('after_session') == [101, ['ArrowEvalPython']],
                       'arrow_udf_hangs_on_vectorized_parquet': not done_v and plan_v.get('udf_nodes') == ['ArrowEvalPython']
                                                                and plan_v.get('scan_batched') is True
                                                                and stage(rows_v, 'completed') is None and waiting > 0,
                       'arrow_udf_completes_on_rows': done_r and rc_r == 0 and plan_r.get('udf_nodes') == ['ArrowEvalPython']
                                                      and plan_r.get('scan_batched') is False
                                                      and completed.get('countries') == 10 and completed.get('orders') == ROWS},
            'timeout_s': HANG_TIMEOUT, 'types': {k: types.get(k) for k in ('arrow_default', 'before_session', 'after_session')},
            'vectorized_plan': {k: plan_v.get(k) for k in ('udf_nodes', 'scan_batched')},
            'rows_plan': {k: plan_r.get(k) for k in ('udf_nodes', 'scan_batched')}, 'rows_exit_code': rc_r,
            'vectorized_stages': [x['stage'] for x in rows_v], 'rows_stages': [x['stage'] for x in rows_r],
            'executors_waiting_on_python': waiting,
            'dump_threads~': dump.count('\n"'), 'waiting_stack': stack_frames(blocks[0]) if blocks else []}


def scala3():
    implicits = run(['./sbt.sh', '07-spark/scala3', 'implicits/compile'], check=False)
    itext = implicits.stdout + implicits.stderr
    _, err39 = java('07-spark/scala3/frames/target/stage/lib', 'frames')
    rows37, _ = java('07-spark/scala3/frames37/target/stage/lib', 'frames')
    ref = scala_timing()[0]['dataframe'][0]['reference']  # эталон модуля на Scala 2.13: заказы и копейки по странам
    scala213 = [{'amount': sum(c for _, _, c in ref) / 100}]
    mirror = {}
    for name, lib in (('scala39', '07-spark/scala3/frames/target/stage/lib'), ('scala37', '07-spark/scala3/frames37/target/stage/lib')):
        out, _, _, _, _ = container(BUILD_IMAGE, "mkdir -p /tmp/m && javac -d /tmp/m 07-spark/scala3/diag/Mirror.java && java -cp '/tmp/m:%s/*' Mirror" % lib)
        mirror[name] = [l for l in out.splitlines() if l.strip()][-1] if out.strip() else ''
    rows_enc, _ = java('07-spark/scala3/encoders37/target/stage/lib', 'encoders')
    f37 = rows37[0] if rows37 else {}
    enc = rows_enc[0] if rows_enc else {}
    error39 = next((l for l in err39.splitlines() if 'Exception' in l), '')
    return {'actual': {'implicits_need_typetag': implicits.returncode != 0 and 'Unable to find encoder for type Order' in itext
                                                 and 'TypeTag[Order]' in itext,
                       'scala39_no_session': 'Cannot find a SparkSession implementation on the Classpath' in error39,
                       'scala39_reflection_fails': 'class Array does not have a member apply' in mirror['scala39']
                                                   and mirror['scala37'] == 'companion object SparkSession',
                       'scala37_dataframe_works': f37.get('countries') == 10 and f37.get('orders') == ROWS
                                                  and scala213 != [] and f37.get('amount') == scala213[0]['amount']
                                                  and f37.get('rdd_lambda_sum') == 1501500 and f37.get('scala_library') == 'scala-library-2.13.18.jar',
                       'encoders_binary_incompatible': enc.get('ok') is False and enc.get('outcome', '').startswith('java.lang.NoSuchMethodError')
                                                       and 'ExpressionEncoder' in enc.get('outcome', '')},
            'implicits_error': next((l.strip() for l in itext.splitlines() if 'Unable to find encoder' in l), '').lstrip('[error]').strip(' |'),
            'scala39_error': error39.split(': ', 1)[-1], 'mirror': mirror, 'scala37': f37, 'encoders_outcome': enc.get('outcome', '')}


AXES = {'laziness': laziness, 'catalyst': catalyst, 'shuffle': shuffle, 'joins': joins, 'cache': cache, 'formats': formats,
        'apis': apis, 'pyspark': pyspark, 'python_udf_paths': python_udf_paths, 'scala3': scala3}


def row(key, data):
    a = data['actual']
    return {'kind': 'checks', 'variant': key, 'probe': PROBE, 'cmd': 'python3 scripts/run-checks.py ' + key,
            'actual': a, 'outcome': 'match' if all(a.values()) else 'mismatch', 'detail': describe(key, a),
            **{k: v for k, v in data.items() if k != 'actual'}}


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    if only and only not in AXES:
        raise SystemExit(__doc__)
    failure = None
    try:
        prepare()
        out = [row(k, fn()) for k, fn in AXES.items() if only in (None, k)]
    except BaseException as e:
        failure = e
        raise
    finally:
        try:
            remove(*CONTAINERS)
        except SystemExit as cleanup:
            if failure is None:
                raise
            # Исходная причина уходит дальше, сбой очистки не должен её скрыть — выводим его отдельно.
            print('очистка после сбоя тоже не удалась: %s' % cleanup, file=sys.stderr)
    for r in out:
        print(json.dumps({k: r[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False))
    if only is None:
        (ROOT / 'fixtures').mkdir(exist_ok=True)
        (ROOT / 'fixtures/checks.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in out) + 'COMPLETE\n')


if __name__ == '__main__':
    main()
