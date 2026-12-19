"""Та же задача, что shop.spark.Timing, на PySpark: выручка (qty * price) и число заказов по странам.

    dataframe   — выражения Catalyst, исполняются в JVM;
    udf_pickle  — произведение в Python UDF с useArrow=False: строки в Python по одной, сериализация pickle;
    udf_pandas  — pandas UDF: функция над столбцами pandas.Series, вызов на пачку, обмен через Arrow.
Построчный UDF через Arrow (умолчание PySpark 4.2 для UDF, созданного при активной сессии) не замеряется:
над Parquet с векторным читателем он в 4.2.0 зависает — py/arrow_hang.py.

Прогрев до устойчивой медианы (последние 3 против предыдущих 3, разница до 3%, не меньше MIN_RUNS серий),
затем MEASURED серий. Каждая серия сверяется с эталоном по каждой стране — число заказов и выручка; эталон считается
до замеров, вне измеряемого интервала, целыми копейками. Замер — весь запрос: чтение, агрегация, перемешивание, collect.
    python3 07-spark/py/timing.py <режим>
"""
import json
import statistics
import sys
import time

import pandas as pd
from pyspark.sql import SparkSession, functions as F
from pyspark.sql.types import DoubleType

MIN_RUNS, MAX_RUNS, MEASURED = 8, 30, 6
ORDERS = '07-spark/out/data/orders.parquet'
ROWS = 4_000_000


@F.udf(returnType=DoubleType(), useArrow=False)
def times_pickle(q, p):
    return q * p



@F.pandas_udf(DoubleType())
def times_pandas(q: pd.Series, p: pd.Series) -> pd.Series:
    return q * p


def main():
    mode = sys.argv[1]
    spark = (SparkSession.builder.master('local[4]').appName('stand').config('spark.ui.enabled', 'false').config('spark.ui.showConsoleProgress', 'false')
             .config('spark.driver.memory', '4g').config('spark.sql.session.timeZone', 'UTC').getOrCreate())
    spark.sparkContext.setLogLevel('ERROR')
    product = {'dataframe': lambda: F.col('qty') * F.col('price'), 'udf_pickle': lambda: times_pickle('qty', 'price'),
 'udf_pandas': lambda: times_pandas('qty', 'price')}[mode]

    reference = sorted((r[0], r[1], r[2]) for r in spark.read.parquet(ORDERS).groupBy('country').agg(
        F.count(F.lit(1)), F.sum(F.col('qty').cast('long') * F.round(F.col('price') * 100).cast('long'))).collect())

    def matches(rows):
        got = sorted((r[0], r[1], r[2]) for r in rows)
        return len(got) == len(reference) and all(c == rc and n == rn and abs(a - cents / 100) <= 1e-9 * (cents / 100)
                                                  for (c, a, n), (rc, rn, cents) in zip(got, reference))

    def once():
        t0 = time.perf_counter()
        rows = spark.read.parquet(ORDERS).groupBy('country').agg(F.sum(product()), F.count(F.lit(1))).collect()
        ms = (time.perf_counter() - t0) * 1000
        return ms, len(rows) == 10 and sum(r[2] for r in rows) == ROWS and matches(rows), sum(r[1] for r in rows)

    warm, full, stop = [], True, 'max_runs'
    while len(warm) < MAX_RUNS and stop == 'max_runs':
        ms, ok, _ = once()
        warm.append(ms)
        full = full and ok
        n = len(warm)
        if n >= MIN_RUNS:
            prev = statistics.median(warm[n - 6:n - 3])
            if abs(statistics.median(warm[n - 3:]) - prev) <= 0.03 * prev:
                stop = 'stable'
    runs = [once() for _ in range(MEASURED)]
    full = full and all(r[1] for r in runs)
    print(json.dumps({'lang': 'python', 'mode': mode, 'ms': round(statistics.median(r[0] for r in runs), 1), 'warmup': len(warm),
                      'stop': stop, 'full_work': full, 'reference': [list(x) for x in reference]}))
    spark.stop()


if __name__ == '__main__':
    main()
