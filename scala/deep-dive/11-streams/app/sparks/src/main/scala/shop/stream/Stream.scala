package shop.stream

import java.nio.file.{Files, Path, StandardCopyOption, StandardOpenOption}
import org.apache.spark.sql.{DataFrame, SparkSession}
import org.apache.spark.sql.functions._
import org.apache.spark.sql.streaming.Trigger

// Structured Streaming поверх темы Kafka. MODE: file — приёмник parquet с контрольной точкой; foreach — запись в журнал из foreachBatch,
// foreach-batch-id — результат пакета в файле с номером пакета; CRASH_BATCH — аварийный останов после записи партии и до фиксации; count — чтение итога; watermark/nowatermark — окно по времени события.
object Stream {
  private def env(k: String, d: String) = sys.env.getOrElse(k, d)

  def main(a: Array[String]): Unit = {
    val spark = SparkSession.builder().master("local[2]").appName("s").config("spark.ui.enabled", "false").config("spark.sql.shuffle.partitions", "2").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    import spark.implicits._
    val base = env("DIR", "/tmp/s")
    def source = spark.readStream.format("kafka").option("kafka.bootstrap.servers", env("BOOTSTRAP", "scala-streams-kafka:9092"))
      .option("subscribe", env("TOPIC", "orders")).option("startingOffsets", "earliest").option("maxOffsetsPerTrigger", env("PER_TRIGGER", "100")).load()
      .selectExpr("partition", "offset", "CAST(key AS STRING) key", "CAST(value AS STRING) value")
    env("MODE", "file") match {
      case "file" =>
        val q = source.writeStream.format("parquet").option("path", base + "/data").option("checkpointLocation", base + "/ck").trigger(Trigger.ProcessingTime("500 milliseconds")).start()
        q.awaitTermination(env("RUN_MS", "60000").toLong)
        q.stop()
      case "drain" =>
        source.writeStream.format("parquet").option("path", base + "/data").option("checkpointLocation", base + "/ck").trigger(Trigger.AvailableNow()).start().awaitTermination()
      case m @ ("foreach" | "foreach-batch-id") =>
        val crash = env("CRASH_BATCH", "-1").toLong
        val sink = Path.of(env("SINK", "/tmp/sink.log"))
        val write = (df: DataFrame, id: Long) => {
          val lines = df.collect().map(r => s"${r.getInt(0)}:${r.getLong(1)}:${r.getString(2)}:${r.getString(3)}\n").mkString
          if (m == "foreach") Files.writeString(sink, lines, StandardOpenOption.CREATE, StandardOpenOption.APPEND)
          else Files.move(Files.writeString(Path.of(s"$sink.tmp"), lines), Path.of(s"$sink-$id"), StandardCopyOption.ATOMIC_MOVE)
          if (id == crash) Runtime.getRuntime.halt(137)
        }
        source.writeStream.foreachBatch(write).option("checkpointLocation", base + "/ck").trigger(Trigger.AvailableNow()).start().awaitTermination()
      case "count" =>
        val d = spark.read.parquet(base + "/data")
        println(s"""{"rows":${d.count()},"distinct":${d.select("partition", "offset").distinct().count()}}""")
      case m @ ("watermark" | "nowatermark") =>
        val ev = source.select(to_timestamp($"value").as("ts"))
        val aged = if (m == "watermark") ev.withWatermark("ts", "10 seconds") else ev
        // Приёмник memory не восстанавливается из контрольной точки; пакет надо прочитать, иначе состояние не зафиксируется.
        var windows = Vector.empty[String]
        val capture = (df: DataFrame, _: Long) => { windows ++= df.selectExpr("date_format(window.start, 'HH:mm')", "count").collect().map(r => s""""${r.getString(0)}":${r.getLong(1)}"""); () }
        val q = aged.groupBy(window($"ts", "1 minute")).count().writeStream.outputMode("update").foreachBatch(capture)
          .option("checkpointLocation", base + "/ck-" + m).trigger(Trigger.AvailableNow()).start()
        q.awaitTermination()
        val dropped = q.recentProgress.flatMap(_.stateOperators.map(_.numRowsDroppedByWatermark)).sum
        val total = q.recentProgress.flatMap(_.stateOperators.map(_.numRowsTotal)).lastOption.getOrElse(0L)
        val input = q.recentProgress.map(_.numInputRows).sum
        println(s"""{"mode":"$m","dropped":$dropped,"state_rows":$total,"input_rows":$input,"windows":{${windows.mkString(",")}},"batches":${q.recentProgress.length}}""")
    }
    spark.stop()
  }
}
