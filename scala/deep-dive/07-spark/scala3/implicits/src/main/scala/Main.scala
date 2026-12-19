import org.apache.spark.sql.SparkSession

final case class Order(order_id: Long, customer: Long, sku: String, country: String, qty: Int, price: Double)

// Dataset через энкодеры Spark: spark.implicits выводит Encoder[Order] из TypeTag — механизма рефлексии Scala 2.
@main def implicits(): Unit =
  val spark = SparkSession.builder().master("local[4]").config("spark.ui.enabled", "false").getOrCreate()
  import spark.implicits.*
  val ds = spark.read.parquet("07-spark/out/data/orders.parquet").as[Order]
  println(ds.filter(_.country == "DE").count())
