package shop.spark

import org.apache.spark.sql.functions._
import Common._

// Одна задача четырьмя способами: выручка (qty * price) и число заказов по странам на 4 млн заказов из Parquet.
//   dataframe — выражения Catalyst; dataset — groupByKey с лямбдами над Order; rdd — reduceByKey над Order;
//   udf — DataFrame, но произведение считает Scala UDF.
// Прогрев до устойчивой медианы (последние 5 против предыдущих 5, разница до 3%, не меньше MinRuns серий), затем Measured серий.
// Каждая серия сверяется с эталоном по каждой стране: число заказов и выручка. Эталон считается до замеров, вне измеряемого
// интервала, целыми копейками (цена в данных — ровно два знака), так что порядок суммирования его не меняет.
// Замер — весь запрос: чтение Parquet, агрегация, перемешивание и collect.
//   java ... shop.spark.Timing <dataframe|dataset|rdd|udf>
object Timing {
  val MinRuns = 12; val MaxRuns = 60; val Measured = 10

  def main(args: Array[String]): Unit = {
    val mode = args(0)
    val (spark, _) = session()
    import spark.implicits._
    val times = udf((q: Int, p: Double) => q * p)
    val reference: Seq[(String, Long, Long)] = spark.read.parquet(Orders).groupBy("country")
      .agg(count(lit(1)), sum(col("qty").cast("long") * round(col("price") * 100).cast("long")))
      .collect().map(r => (r.getString(0), r.getLong(1), r.getLong(2))).toSeq.sortBy(_._1)
    def matches(rows: Seq[(String, Double, Long)]): Boolean = {
      val got = rows.sortBy(_._1)
      got.size == reference.size && got.zip(reference).forall { case ((c, amount, n), (rc, rn, cents)) =>
        c == rc && n == rn && math.abs(amount - cents / 100.0) <= 1e-9 * (cents / 100.0) }
    }
    def once(): (Double, Boolean, Double) = {
      val t0 = System.nanoTime()
      val rows: Seq[(String, Double, Long)] = mode match {
        case "dataframe" => spark.read.parquet(Orders).groupBy("country")
          .agg(sum(col("qty") * col("price")), count(lit(1))).collect().map(r => (r.getString(0), r.getDouble(1), r.getLong(2))).toSeq
        case "udf" => spark.read.parquet(Orders).groupBy("country")
          .agg(sum(times(col("qty"), col("price"))), count(lit(1))).collect().map(r => (r.getString(0), r.getDouble(1), r.getLong(2))).toSeq
        case "dataset" => spark.read.parquet(Orders).as[Order].groupByKey(_.country)
          .mapValues(o => (o.qty * o.price, 1L)).reduceGroups((a, b) => (a._1 + b._1, a._2 + b._2)).collect()
          .map { case (c, (s, n)) => (c, s, n) }.toSeq
        case "rdd" => spark.read.parquet(Orders).as[Order].rdd.map(o => (o.country, (o.qty * o.price, 1L)))
          .reduceByKey((a, b) => (a._1 + b._1, a._2 + b._2)).collect().map { case (c, (s, n)) => (c, s, n) }.toSeq
      }
      val ms = (System.nanoTime() - t0) / 1e6
      (ms, rows.size == 10 && rows.map(_._3).sum == Rows && matches(rows), rows.map(_._2).sum)
    }
    val warm = scala.collection.mutable.ArrayBuffer.empty[Double]
    var full = true
    var stop = "max_runs"
    while (warm.size < MaxRuns && stop == "max_runs") {
      val (ms, ok, _) = once(); warm += ms; full &&= ok
      val n = warm.size
      if (n >= MinRuns) {
        val prev = med(warm.slice(n - 10, n - 5).toSeq)
        if (math.abs(med(warm.slice(n - 5, n).toSeq) - prev) <= 0.03 * prev) stop = "stable"
      }
    }
    val runs = (1 to Measured).map(_ => once())
    full &&= runs.forall(_._2)
    println(s"""{"lang":"scala","mode":"$mode","ms":${"%.1f".format(med(runs.map(_._1)))},"warmup":${warm.size},"stop":"$stop",""" +
      s""""full_work":$full,"reference":${reference.map { case (c, n, cents) => s"""["$c",$n,$cents]""" }.mkString("[", ",", "]")}}""")
    spark.stop()
  }
}
