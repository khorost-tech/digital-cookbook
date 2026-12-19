import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._
import org.apache.spark.sql.execution.SparkPlan
import org.apache.spark.sql.execution.adaptive.{AdaptiveSparkPlanExec, QueryStageExec}
import org.apache.spark.sql.execution.joins.{BroadcastHashJoinExec, SortMergeJoinExec}

// Тест задания: маленький набор на local[2], проверка результата и плана. Последний тест специально красный: контроль проверки плана.
class PlanSuite extends munit.FunSuite {
  lazy val spark: SparkSession = SparkSession.builder().master("local[2]").appName("t").config("spark.ui.enabled", "false").getOrCreate()
  override def afterAll(): Unit = spark.stop()

  private def joined() = {
    val s = spark; import s.implicits._
    val orders = Seq((1L, "DE", 100L), (2L, "DE", 200L), (3L, "FR", 50L)).toDF("id", "country", "cents")
    val names = Seq(("DE", "Germany"), ("FR", "France")).toDF("country", "name")
    orders.join(names, "country").groupBy("name").agg(sum("cents").as("cents"))
  }
  private def thresholds[T](planner: String, adaptive: String)(f: => T): T = {
    spark.conf.set("spark.sql.autoBroadcastJoinThreshold", planner)
    spark.conf.set("spark.sql.adaptive.autoBroadcastJoinThreshold", adaptive)
    f
  }
  private val expected = Map("Germany" -> 300L, "France" -> 50L)
  private def rows(df: org.apache.spark.sql.DataFrame) = df.collect().map(r => r.getString(0) -> r.getLong(1)).toMap

  // Соединения в дереве финального плана — по классам операторов, с заходом внутрь завершённых стадий запроса.
  private def joinsIn(plan: SparkPlan): Seq[String] = plan match {
    case s: QueryStageExec        => joinsIn(s.plan)
    case _: BroadcastHashJoinExec => Seq("broadcast") ++ plan.children.flatMap(joinsIn)
    case _: SortMergeJoinExec     => Seq("sort_merge") ++ plan.children.flatMap(joinsIn)
    case _                        => plan.children.flatMap(joinsIn)
  }
  private def finalJoins(df: org.apache.spark.sql.DataFrame): Seq[String] = df.queryExecution.executedPlan match {
    case a: AdaptiveSparkPlanExec =>
      assert(a.toString.contains("isFinalPlan=true"), a.toString)
      joinsIn(a.executedPlan)
    case other => fail("ожидался адаптивный план: " + other)
  }

  // Выбор планировщика до запуска: при AQE план ещё может измениться во время выполнения.
  test("planned-broadcast-before-run") { thresholds("10485760", "10485760") { assert(joined().queryExecution.executedPlan.toString.contains("BroadcastHashJoin")) } }

  // Результат и финальный план одного и того же DataFrame после выполнения.
  test("final-plan-broadcast") { thresholds("10485760", "10485760") {
    val df = joined(); assertEquals(rows(df), expected); assertEquals(finalJoins(df), Seq("broadcast"))
  } }
  test("final-plan-without-broadcast-is-sort-merge") { thresholds("-1", "-1") {
    val df = joined(); assertEquals(rows(df), expected); assertEquals(finalJoins(df), Seq("sort_merge"))
  } }
  test("control-plan-assertion-red") { thresholds("-1", "-1") {
    val df = joined(); rows(df)
    assert(finalJoins(df) == Seq("broadcast"), "control-expected-broadcast")
  } }
}
