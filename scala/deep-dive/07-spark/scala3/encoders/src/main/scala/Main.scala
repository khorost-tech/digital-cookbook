import org.apache.spark.sql.SparkSession
import scala3encoders.given

final case class Order(order_id: Long, customer: Long, sku: String, country: String, qty: Int, price: Double)

// Dataset через энкодеры для Scala 3 (spark-scala3-encoders): выводятся при компиляции, без TypeTag.
@main def encoders(): Unit =
  val spark = SparkSession.builder().master("local[4]").config("spark.ui.enabled", "false").getOrCreate()
  spark.sparkContext.setLogLevel("ERROR")
  // Throwable, а не Try: несовместимость версий проявляется как LinkageError, а Try пропускает её как фатальную.
  val result: Either[Throwable, Int] =
    try Right(spark.read.parquet("07-spark/out/data/orders.parquet").as[Order].filter(_.country == "DE").map(_.qty).reduce(_ + _))
    catch case e: Throwable => Left(e)
  val outcome = result.fold(e => e.getClass.getName + ": " + Option(e.getMessage).getOrElse("").linesIterator.nextOption().getOrElse(""), _.toString)
  println(s"""{"probe":"scala3_encoders","ok":${result.isRight},"outcome":"${outcome.replace("\"", "'")}"}""")
  spark.stop()
