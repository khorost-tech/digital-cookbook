package shop.spark

import org.apache.spark.sql.functions._
import Common._

// Данные стенда: 4 млн заказов, 100 000 покупателей, 1000 артикулов, 10 стран; значения — из хеша номера заказа,
// поэтому одинаковы от запуска к запуску. skewed — те же заказы, но половина принадлежит покупателю 0.
// Пишутся Parquet (8 файлов) и CSV с заголовком (8 файлов), справочник покупателей — Parquet.
object Gen {
  def main(args: Array[String]): Unit = {
    val (spark, _) = session()
    val countries = Seq("DE", "FR", "IT", "ES", "PL", "NL", "SE", "CZ", "AT", "PT")
    def h(seed: Int) = pmod(xxhash64(col("id"), lit(seed)), lit(Long.MaxValue))
    val orders = spark.range(Rows).select(
      col("id").as("order_id"),
      (h(1) % 100000).as("customer"),
      concat(lit("sku-"), (h(2) % 1000).cast("string")).as("sku"),
      element_at(array(countries.map(lit): _*), ((h(3) % 10) + 1).cast("int")).as("country"),
      ((h(4) % 5) + 1).cast("int").as("qty"),
      ((h(5) % 10000) / 100.0).as("price"))
    orders.repartition(8).write.mode("overwrite").parquet(Orders)
    orders.repartition(8).write.mode("overwrite").option("header", "true").csv(OrdersCsv)
    orders.withColumn("customer", when(col("order_id") % 2 === 0, lit(0L)).otherwise(col("customer")))
      .repartition(8).write.mode("overwrite").parquet(Skewed)
    spark.range(100000).select(col("id").as("customer"),
      element_at(array(lit("retail"), lit("wholesale"), lit("online")), ((pmod(col("id"), lit(3))) + 1).cast("int")).as("segment"))
      .repartition(2).write.mode("overwrite").parquet(Customers)
    println(s"""{"probe":"gen","orders":${spark.read.parquet(Orders).count()},"skewed":${spark.read.parquet(Skewed).count()}}""")
    spark.stop()
  }
}
