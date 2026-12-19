package shop.spark

import org.apache.spark.sql.{AnalysisException, DataFrame, SparkSession}
import org.apache.spark.sql.execution.{FileSourceScanExec, QueryExecution, SparkPlan}
import org.apache.spark.sql.execution.columnar.InMemoryTableScanExec
import org.apache.spark.sql.util.QueryExecutionListener
import org.apache.spark.sql.functions._
import org.apache.spark.sql.types._
import scala.jdk.CollectionConverters._
import scala.util.Try
import Common._

// Пробы статьи 7; строка JSON на опыт.  java ... shop.spark.Probe <laziness|catalyst|shuffle|joins|cache|formats>
object Probe {
  def plan(df: DataFrame): String = df.queryExecution.executedPlan.toString

  // Поле плана сканирования Parquet: PushedFilters: [...], ReadSchema: struct<...>.
  def pushed(p: String): String = """PushedFilters: \[([^\]]*)\]""".r.findFirstMatchIn(p).map(_.group(1)).getOrElse("?")
  def readSchema(p: String): Int = """ReadSchema: struct<([^>]*)>""".r.findFirstMatchIn(p).map(_.group(1).split(",").count(_.contains(":"))).getOrElse(-1)

  // Доля самой большой задачи этапа в прочитанных при перемешивании строках.
  def maxShare(ts: List[TaskStat]): Double = {
    val total = ts.map(_.shuffleReadRecords).sum.toDouble
    if (total == 0) 0 else ts.map(_.shuffleReadRecords).max / total
  }

  def laziness(spark: SparkSession, m: Metrics): String = {
    // Чтение Parquet само запускает задачу: схему берут из футера файла. Трансформации считаются после него.
    m.reset()
    val source = spark.read.parquet(Orders)
    drain(spark); val readJobs = m.jobs.get
    m.reset()
    val df = source.filter(col("qty") > 3).groupBy("country").agg(sum("qty").as("qty"))
    drain(spark); val afterTransform = m.jobs.get
    val rows = df.collect().length
    drain(spark); val afterAction = m.jobs.get
    // Ошибка в имени столбца: анализ плана — сразу при описании, ещё до любого действия.
    m.reset()
    val typo = Try(source.select(col("qtty")))
    drain(spark); val typoJobs = m.jobs.get
    val condition = typo.failed.toOption.collect { case e: AnalysisException => e.getCondition }.getOrElse("no error")
    // Чтение CSV: схема из файла (inferSchema), только заголовок, явная схема.
    def jobsOf(read: => DataFrame): Int = { m.reset(); read; drain(spark); m.jobs.get }
    val inferJobs = jobsOf(spark.read.option("header", "true").option("inferSchema", "true").csv(OrdersCsv))
    val headerJobs = jobsOf(spark.read.option("header", "true").csv(OrdersCsv))
    val schema = StructType(Seq(StructField("order_id", LongType), StructField("customer", LongType), StructField("sku", StringType),
      StructField("country", StringType), StructField("qty", IntegerType), StructField("price", DoubleType)))
    val schemaJobs = jobsOf(spark.read.option("header", "true").schema(schema).csv(OrdersCsv))
    s"""{"probe":"laziness","parquet_read_jobs":$readJobs,"jobs_after_transformations":$afterTransform,"jobs_after_collect":$afterAction,"result_rows":$rows,""" +
      s""""typo_failed":${typo.isFailure},"typo_condition":${q(condition)},"typo_jobs":$typoJobs,""" +
      s""""csv_infer_schema_jobs":$inferJobs,"csv_header_only_jobs":$headerJobs,"csv_explicit_schema_jobs":$schemaJobs}"""
  }

  def catalyst(spark: SparkSession, m: Metrics): String = {
    import spark.implicits._
    val isDE = udf((c: String) => c == "DE")
    val frame = spark.read.parquet(Orders).filter(col("country") === "DE").select("qty")
    val typed = spark.read.parquet(Orders).as[Order].filter(_.country == "DE").map(_.qty)
    val withUdf = spark.read.parquet(Orders).filter(isDE(col("country"))).select("qty")
    val (pf, pt, pu) = (plan(frame), plan(typed.toDF()), plan(withUdf))
    // Тот же результат у всех трёх; сколько строк прочитано из файлов.
    def result(df: DataFrame): Long = df.agg(sum(df.columns.head)).first().getLong(0)
    val (sf, st, su) = (result(frame), result(typed.toDF()), result(withUdf))
    s"""{"probe":"catalyst","frame_pushed":${q(pushed(pf))},"frame_read_columns":${readSchema(pf)},""" +
      s""""typed_pushed":${q(pushed(pt))},"typed_read_columns":${readSchema(pt)},""" +
      s""""udf_pushed":${q(pushed(pu))},"udf_read_columns":${readSchema(pu)},""" +
      s""""same_result":${sf == st && st == su},"qty_sum":$sf}"""
  }

  // Полное исполнение без вывода результата: запись в источник noop.
  def run(df: DataFrame): Unit = df.write.format("noop").mode("overwrite").save()

  // Этап, который прочитал при перемешивании больше всего строк, — и его задачи.
  def heaviest(m: Metrics): (StageStat, List[TaskStat]) = {
    val st = m.allStages.filter(_.shuffleReadRecords > 0).maxBy(_.shuffleReadRecords)
    (st, m.all.filter(_.stage == st.stage))
  }

  def shuffle(spark: SparkSession, m: Metrics): String = {
    // Перекос: половина заказов — у покупателя 0. Сначала без AQE, 16 партиций перемешивания.
    spark.conf.set("spark.sql.adaptive.enabled", "false"); spark.conf.set("spark.sql.shuffle.partitions", "16")
    spark.conf.set("spark.sql.autoBroadcastJoinThreshold", "-1")
    val skewed = spark.read.parquet(Skewed)
    val customers = spark.read.parquet(Customers)
    // Группировка с count: частичная агрегация до перемешивания сворачивает 2 млн строк покупателя 0 в несколько.
    m.reset(); run(skewed.groupBy("customer").count()); drain(spark)
    val (groupStage, groupTasks) = heaviest(m)
    // Соединение несёт строки целиком: перекос доходит до задачи. Итог — по сегментам.
    def report(df: DataFrame) = df.groupBy("segment").agg(sum(col("qty") * col("price")).as("amount"), count(col("sku")).as("orders"))
    def joined(df: DataFrame): (Array[(String, Double, Long)], StageStat, List[TaskStat], String) = {
      m.reset()
      val rows = df.collect().map(r => (r.getString(0), r.getDouble(1), r.getLong(2))).sortBy(_._1)
      drain(spark)
      val (st, ts) = heaviest(m)
      (rows, st, ts, df.queryExecution.executedPlan.toString)
    }
    val (plainRows, plainStage, plainTasks, _) = joined(report(skewed.join(customers, "customer")))
    // Соль: к ключу перекошенной стороны — номер из 16 от хеша номера заказа, справочник размножен на все 16 номеров.
    // От хеша, а не от order_id % 16: у покупателя 0 только чётные номера, и остаток дал бы ему лишь 8 значений соли.
    val salt = 16
    val saltedFacts = skewed.withColumn("salt", pmod(xxhash64(col("order_id")), lit(salt)))
    val hot = saltedFacts.filter(col("customer") === 0).groupBy("salt").count().collect().map(_.getLong(1))
    // Для сравнения — соль остатком order_id % 16: у покупателя 0 все чётные заказы и лишь несколько нечётных.
    val byMod = skewed.filter(col("customer") === 0).groupBy(pmod(col("order_id"), lit(salt))).count().collect().map(_.getLong(1)).sorted
    val (modLight, modHeavy) = byMod.partition(_ < 1000)
    val saltedDim = customers.withColumn("salt", explode(sequence(lit(0), lit(salt - 1))))
    val (saltRows, saltStage, saltTasks, _) = joined(report(saltedFacts.join(saltedDim, Seq("customer", "salt"))))
    // AQE: разбиение перекошенной партиции. Пороги снижены под объём стенда: на реальных данных — 256 МБ и 64 МБ по умолчанию.
    spark.conf.set("spark.sql.adaptive.enabled", "true"); spark.conf.set("spark.sql.shuffle.partitions", "200")
    spark.conf.set("spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes", "1MB")
    spark.conf.set("spark.sql.adaptive.advisoryPartitionSizeInBytes", "1MB")
    def aqe(enabled: Boolean) = {
      spark.conf.set("spark.sql.adaptive.skewJoin.enabled", enabled.toString)
      joined(report(spark.read.parquet(Skewed).join(spark.read.parquet(Customers), "customer")))
    }
    val (aqeOffRows, aqeOffStage, aqeOffTasks, aqeOffPlan) = aqe(false)
    val (aqeOnRows, aqeOnStage, aqeOnTasks, aqePlan) = aqe(true)
    val same = Seq(saltRows, aqeOffRows, aqeOnRows).forall(r => r.length == plainRows.length && r.zip(plainRows).forall { case (a, b) =>
      a._1 == b._1 && a._3 == b._3 && math.abs(a._2 - b._2) <= 1e-6 * math.abs(b._2) })
    // AQE: сколько задач у этапа после перемешивания на 200 партиций — без AQE и с ним.
    def reduceTasks(on: Boolean): Int = {
      spark.conf.set("spark.sql.adaptive.enabled", on.toString)
      m.reset(); run(spark.read.parquet(Orders).groupBy("country").count()); drain(spark)
      heaviest(m)._1.tasks
    }
    val (tasksOff, tasksOn) = (reduceTasks(false), reduceTasks(true))
    def f(x: Double) = "%.3f".format(x)
    s"""{"probe":"shuffle","group_tasks":${groupStage.tasks},"group_max_share":${f(maxShare(groupTasks))},""" +
      s""""join_tasks":${plainStage.tasks},"join_max_share":${f(maxShare(plainTasks))},""" +
      s""""salted_tasks":${saltStage.tasks},"salted_max_share":${f(maxShare(saltTasks))},""" +
      s""""hot_key_salts":${hot.length},"hot_key_salt_min":${hot.min},"hot_key_salt_max":${hot.max},""" +
      s""""hot_key_mod_values":${byMod.length},"hot_key_mod_heavy":${modHeavy.length},"hot_key_mod_heavy_min":${modHeavy.minOption.getOrElse(0L)},""" +
      s""""hot_key_mod_light_max":${modLight.maxOption.getOrElse(0L)},"hot_key_mod_light":[${modLight.mkString(",")}],""" +
      s""""aqe_off_split":${aqeOffPlan.contains("skew=true")},"aqe_off_max_share":${f(maxShare(aqeOffTasks))},""" +
      s""""aqe_on_split":${aqePlan.contains("skew=true")},"aqe_on_tasks":${aqeOnStage.tasks},"aqe_on_max_share":${f(maxShare(aqeOnTasks))},""" +
      s""""same_result":$same,"orders_joined":${plainRows.map(_._3).sum},""" +
      s""""reduce_tasks_aqe_off":$tasksOff,"reduce_tasks_aqe_on":$tasksOn}"""
  }

  def exchanges(p: String): (Int, Int) = ("""Exchange hashpartitioning""".r.findAllIn(p).size, """BroadcastExchange""".r.findAllIn(p).size)

  def joins(spark: SparkSession, m: Metrics): String = {
    // Заказы и справочник покупателей (100 000 строк). По умолчанию справочник меньше порога broadcast (10 МБ).
    spark.conf.set("spark.sql.adaptive.enabled", "false")
    def q() = spark.read.parquet(Orders).join(spark.read.parquet(Customers), "customer").groupBy("segment").count()
    def measure(): (String, Long, Long) = {
      val df = q()
      m.reset(); val n = df.collect().map(_.getLong(1)).sum; drain(spark)
      (df.queryExecution.executedPlan.toString, n, m.all.map(_.shuffleWriteBytes).sum)
    }
    val (bp, bn, bw) = measure()
    spark.conf.set("spark.sql.autoBroadcastJoinThreshold", "-1")
    val (sp, sn, sw) = measure()
    val ((bh, bb), (sh, sb)) = (exchanges(bp), exchanges(sp))
    s"""{"probe":"joins","default_broadcast_hash_join":${bp.contains("BroadcastHashJoin")},"default_shuffles":$bh,"default_broadcasts":$bb,"default_shuffle_bytes":$bw,""" +
      s""""disabled_sort_merge_join":${sp.contains("SortMergeJoin")},"disabled_shuffles":$sh,"disabled_broadcasts":$sb,"disabled_shuffle_bytes":$sw,""" +
      s""""same_count":${bn == sn},"orders_joined":$bn}"""
  }

  // Строки, выданные сканами Parquet: в плане самого действия и в плане кешированного набора (InMemoryRelation).
  def scans(p: SparkPlan): Long = p.collect { case s: FileSourceScanExec => s.metrics("numOutputRows").value }.sum
  def cachedScans(p: SparkPlan): Long = p.collect { case m: InMemoryTableScanExec => scans(m.relation.cachedPlan) }.sum

  def cache(spark: SparkSession, m: Metrics): String = {
    // Один и тот же отфильтрованный набор — для двух действий. Для каждого действия — строки, выданные сканом Parquet
    // в его плане и в плане кеша (метрика накопительная: если она не выросла, кеш Parquet заново не читал).
    // AQE выключен, чтобы план действия был обычным деревом узлов.
    spark.conf.set("spark.sql.adaptive.enabled", "false")
    val actions = new java.util.concurrent.ConcurrentLinkedQueue[(Long, Long)]()
    val listener = new QueryExecutionListener {
      def onSuccess(funcName: String, qe: QueryExecution, durationNs: Long): Unit =
        actions.add((scans(qe.executedPlan), cachedScans(qe.executedPlan)))
      def onFailure(funcName: String, qe: QueryExecution, exception: Exception): Unit = ()
    }
    spark.listenerManager.register(listener)
    def twice(cached: Boolean): (Long, Long, Long, List[(Long, Long)]) = {
      val df = spark.read.parquet(Orders).filter(col("qty") > 3)
      if (cached) df.cache()
      m.reset(); actions.clear()
      val n = df.count(); val s = df.agg(sum("qty")).first().getLong(0)
      drain(spark)
      val per = actions.asScala.toList
      if (cached) df.unpersist(blocking = true)
      (n, s, m.all.map(_.inputRecords).sum, per)
    }
    val (n1, s1, r1, p1) = twice(false)
    val (n2, s2, r2, p2) = twice(true)
    spark.listenerManager.unregister(listener)
    def js(p: List[(Long, Long)]) = p.map { case (a, b) => s"[$a,$b]" }.mkString("[", ",", "]")
    s"""{"probe":"cache","rows":$n1,"same_result":${n1 == n2 && s1 == s2},"plain_scans":${js(p1)},"cached_scans":${js(p2)},""" +
      s""""records_read_plain":$r1,"records_read_cached":$r2}"""
  }

  // Сжатый размер каждого столбца по футерам файлов Parquet: сколько байт читатель должен поднять ради столбца.
  // Метрика bytesRead у задач Spark для Parquet на стенде непригодна (десятки килобайт на столбец из 4 млн значений).
  def columnBytes(dir: String): Map[String, Long] = {
    import org.apache.parquet.hadoop.ParquetFileReader
    import org.apache.parquet.hadoop.util.HadoopInputFile
    val conf = new org.apache.hadoop.conf.Configuration()
    new java.io.File(dir).listFiles().filter(_.getName.endsWith(".parquet")).toList.flatMap { f =>
      val r = ParquetFileReader.open(HadoopInputFile.fromPath(new org.apache.hadoop.fs.Path(f.getPath), conf))
      try r.getFooter.getBlocks.asScala.toList.flatMap(_.getColumns.asScala.map(c => c.getPath.toDotString -> c.getTotalSize))
      finally r.close()
    }.groupBy(_._1).map { case (k, v) => k -> v.map(_._2).sum }
  }

  def formats(spark: SparkSession, m: Metrics): String = {
    // Размер на диске и чтение одного столбца: Parquet (колоночный, сжатый) против CSV (строки текстом).
    def size(dir: String): Long = new java.io.File(dir).listFiles().filter(f => f.getName.startsWith("part-")).map(_.length).sum
    val schema = spark.read.parquet(Orders).schema
    def one(df: DataFrame): (Long, Long) = { m.reset(); val s = df.agg(sum("qty")).first().getLong(0); drain(spark)
      (s, m.all.map(_.inputBytes).sum) }
    val (ps, _) = one(spark.read.parquet(Orders))
    val (cs, cb) = one(spark.read.option("header", "true").schema(schema).csv(OrdersCsv))
    val cols = columnBytes(Orders)
    val colsJson = cols.toList.sortBy(_._1).map { case (k, v) => s""""$k":$v""" }.mkString("{", ",", "}")
    s"""{"probe":"formats","parquet_bytes":${size(Orders)},"csv_bytes":${size(OrdersCsv)},"same_sum":${ps == cs},""" +
      s""""parquet_column_bytes":$colsJson,"csv_one_column_bytes_read":$cb}"""
  }

  def main(args: Array[String]): Unit = {
    val (spark, m) = session()
    try println(args(0) match {
      case "laziness" => laziness(spark, m)
      case "catalyst" => catalyst(spark, m)
      case "shuffle"  => shuffle(spark, m)
      case "joins"    => joins(spark, m)
      case "cache"    => cache(spark, m)
      case "formats"  => formats(spark, m)
    })
    finally spark.stop()
  }
}
