"""Построчный Python UDF через Arrow над Parquet в PySpark 4.2.0.

Сначала — какой путь исполнения получает UDF: тип задаётся при создании, по настройке активной сессии
(spark.sql.execution.pythonUDF.arrow.enabled, по умолчанию true). Созданный до сессии UDF остаётся pickle (100),
созданный при сессии — Arrow (101). Затем — агрегация заказов с Arrow-UDF:

    vectorized — векторный читатель Parquet включён (по умолчанию): вход UDF — столбцовые пачки;
    rows       — векторный читатель выключен (контроль: тот же UDF, вход построчный).

Строки печатаются сразу (flush): зависание определяет run-checks.py по таймауту и подтверждает дампом потоков JVM;
строка «plan» — план самой агрегации (путь UDF и режим скана), «before_collect» — что повисло исполнение запроса.
    python3 07-spark/py/arrow_hang.py <vectorized|rows>
"""
import json
import re
import sys

from pyspark.sql import SparkSession, functions as F
from pyspark.sql.types import DoubleType

mode = sys.argv[1]
before = F.udf(lambda q, p: q * p, DoubleType())
spark = (SparkSession.builder.master('local[4]').config('spark.ui.enabled', 'false').config('spark.ui.showConsoleProgress', 'false')
         .config('spark.driver.memory', '4g')
         .config('spark.sql.parquet.enableVectorizedReader', 'true' if mode == 'vectorized' else 'false').getOrCreate())
spark.sparkContext.setLogLevel('ERROR')
after = F.udf(lambda q, p: q * p, DoubleType())
df = spark.read.parquet('07-spark/out/data/orders.parquet')


def node(u):
    plan = df.select(u('qty', 'price'))._jdf.queryExecution().executedPlan().toString()
    return sorted(set(re.findall(r'\w*EvalPython\w*', plan)))


print(json.dumps({'stage': 'types', 'arrow_default': spark.conf.get('spark.sql.execution.pythonUDF.arrow.enabled'),
                  'before_session': [before.evalType, node(before)], 'after_session': [after.evalType, node(after)]}), flush=True)
query = df.groupBy('country').agg(F.sum(after('qty', 'price')), F.count(F.lit(1)))
# План самой агрегации до исполнения: путь UDF и режим скана Parquet (Batched: true — векторный читатель, столбцовые пачки).
plan = query._jdf.queryExecution().executedPlan().toString()
print(json.dumps({'stage': 'plan', 'mode': mode, 'udf_nodes': sorted(set(re.findall(r'\w*EvalPython\w*', plan))),
                  'scan_batched': 'Batched: true' in plan}), flush=True)
print(json.dumps({'stage': 'before_collect', 'mode': mode}), flush=True)
rows = query.collect()
print(json.dumps({'stage': 'completed', 'mode': mode, 'countries': len(rows), 'orders': sum(r[2] for r in rows)}), flush=True)
spark.stop()
