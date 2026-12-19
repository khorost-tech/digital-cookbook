package shop.spark

import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.atomic.AtomicInteger
import org.apache.spark.BusAccess
import org.apache.spark.scheduler.{SparkListener, SparkListenerJobStart, SparkListenerStageCompleted, SparkListenerTaskEnd}
import org.apache.spark.sql.SparkSession
import scala.jdk.CollectionConverters._

// Заказ — та же строка, что в файлах out/data; для Dataset и RDD.
final case class Order(order_id: Long, customer: Long, sku: String, country: String, qty: Int, price: Double)

// Метрики одной задачи: этап, прочитано из источника (строк и байт), прочитано и записано при перемешивании.
final case class TaskStat(stage: Int, inputRecords: Long, inputBytes: Long, shuffleReadRecords: Long, shuffleWriteBytes: Long)

// Этап целиком: сколько задач и сколько строк он прочитал при перемешивании (0 — этап читает источник).
final case class StageStat(stage: Int, tasks: Int, shuffleReadRecords: Long)

class Metrics extends SparkListener {
  val jobs = new AtomicInteger()
  val tasks = new ConcurrentLinkedQueue[TaskStat]()
  val stages = new ConcurrentLinkedQueue[StageStat]()
  override def onStageCompleted(e: SparkListenerStageCompleted): Unit = {
    val i = e.stageInfo
    stages.add(StageStat(i.stageId, i.numTasks, Option(i.taskMetrics).map(_.shuffleReadMetrics.recordsRead).getOrElse(0L)))
  }
  override def onJobStart(e: SparkListenerJobStart): Unit = jobs.incrementAndGet()
  override def onTaskEnd(e: SparkListenerTaskEnd): Unit = Option(e.taskMetrics).foreach { m =>
    tasks.add(TaskStat(e.stageId, m.inputMetrics.recordsRead, m.inputMetrics.bytesRead,
      m.shuffleReadMetrics.recordsRead, m.shuffleWriteMetrics.bytesWritten))
  }
  def all: List[TaskStat] = tasks.asScala.toList
  def allStages: List[StageStat] = stages.asScala.toList
  def reset(): Unit = { jobs.set(0); tasks.clear(); stages.clear() }
}

object Common {
  val Data = sys.env.getOrElse("DATA", "07-spark/out/data")
  val Orders = Data + "/orders.parquet"
  val OrdersCsv = Data + "/orders.csv"
  val Skewed = Data + "/skewed.parquet"
  val Customers = Data + "/customers.parquet"
  val Rows = 4000000L

  // local[4]: драйвер и четыре исполнителя-потока в одной JVM. UI выключен; число партиций перемешивания — по умолчанию (200).
  def session(extra: (String, String)*): (SparkSession, Metrics) = {
    val b = SparkSession.builder().master("local[4]").appName("stand").config("spark.ui.enabled", "false")
      .config("spark.sql.session.timeZone", "UTC")
    val spark = extra.foldLeft(b) { case (acc, (k, v)) => acc.config(k, v) }.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    val m = new Metrics
    spark.sparkContext.addSparkListener(m)
    (spark, m)
  }

  def drain(spark: SparkSession): Unit = BusAccess.drain(spark.sparkContext)

  def q(s: String): String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", " ") + "\""

  def med(xs: Seq[Double]): Double = { val s = xs.sorted; s(s.size / 2) }
}
