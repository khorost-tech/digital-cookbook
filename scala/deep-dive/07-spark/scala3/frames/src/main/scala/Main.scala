import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions.*

// Scala 3 и Spark через сборки под 2.13: DataFrame-агрегация и RDD с лямбдой (замыкание Scala 3 сериализуется в задачу).
@main def frames(): Unit =
  val spark = SparkSession.builder().master("local[4]").config("spark.ui.enabled", "false").getOrCreate()
  spark.sparkContext.setLogLevel("ERROR")
  val rows = spark.read.parquet("07-spark/out/data/orders.parquet").groupBy("country")
    .agg(sum(col("qty") * col("price")), count(lit(1))).collect()
  val amount = rows.map(_.getDouble(1)).sum
  val orders = rows.map(_.getLong(2)).sum
  val factor = 3
  val rdd = spark.sparkContext.parallelize(1 to 1000, 4).map(_ * factor).sum().toLong
  val lib = classOf[scala.collection.immutable.List[?]].getProtectionDomain.getCodeSource.getLocation.getPath.split('/').last
  println(s"""{"probe":"scala3_frames","countries":${rows.length},"orders":$orders,"amount":${"%.2f".format(amount)},"rdd_lambda_sum":$rdd,"scala_library":"$lib"}""")
  spark.stop()
