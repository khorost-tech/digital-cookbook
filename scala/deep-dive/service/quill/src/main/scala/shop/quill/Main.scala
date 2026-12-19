package shop.quill

import io.getquill.SnakeCase
import io.getquill.jdbczio.Quill
import shop.Line
import zio.*

// Проба слоя на Quill против живого Postgres: строка JSON на опыт. DB_URL — адрес базы.
object Main extends ZIOAppDefault:
  val url = sys.env.getOrElse("DB_URL", "jdbc:postgresql://localhost:5432/shop")

  val dataSource: ZLayer[Any, Throwable, javax.sql.DataSource] = ZLayer.scoped {
    ZIO.fromAutoCloseable(ZIO.attempt {
      val c = com.zaxxer.hikari.HikariConfig()
      c.setJdbcUrl(url); c.setUsername("postgres"); c.setPassword("postgres")
      com.zaxxer.hikari.HikariDataSource(c)
    })
  }

  def statements(ds: javax.sql.DataSource): Task[Long] = ZIO.attemptBlocking {
    val c = ds.getConnection
    try
      val r = c.createStatement().executeQuery(
        "select coalesce(sum(calls), 0)::bigint from pg_stat_statements where (query ilike '%order_lines%' or query ilike '%from orders%') " +
          "and query not ilike '%pg_stat_statements%'")
      r.next(); r.getLong(1)
    finally c.close()
  }

  def reset(ds: javax.sql.DataSource): Task[Unit] = ZIO.attemptBlocking {
    val c = ds.getConnection
    try c.createStatement().execute("select pg_stat_statements_reset()") finally c.close()
  }.unit

  def q(s: String): String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", " ") + "\""

  def median(xs: List[Double]): Double = { val s = xs.sorted; s(s.size / 2) }

  def timed[R, E, A](z: ZIO[R, E, A]): ZIO[R, E, (A, Double)] =
    Clock.nanoTime.flatMap(t0 => z.flatMap(a => Clock.nanoTime.map(t1 => (a, (t1 - t0) / 1e6))))

  val program = for
    repo      <- ZIO.service[Repo]
    ds        <- ZIO.service[javax.sql.DataSource]
    before    <- repo.available("sku-1")
    before2   <- repo.available("sku-2")
    failed    <- repo.reserve(List(Line("sku-1", 2, 0), Line("sku-2", 5000, 0))).either
    afterFail <- repo.available("sku-1")
    afterFail2 <- repo.available("sku-2")
    negative  <- repo.reserve(List(Line("sku-1", -2, 0))).either
    afterNeg  <- repo.available("sku-1")
    ok        <- repo.reserve(List(Line("sku-1", 2, 0), Line("sku-2", 3, 0))).either
    afterOk   <- repo.available("sku-1")
    afterOk2  <- repo.available("sku-2")
    mapped    <- repo.mappedTypo.either
    reason     = (r: Either[Throwable, Unit]) => q(r.left.toOption.map(_.getMessage).getOrElse(""))
    _         <- Console.printLine(s"""{"probe":"quill_tx","before":$before,"failed":${failed.isLeft},"fail_reason":${reason(failed)},"after_failed":$afterFail,""" +
                   s""""negative_rejected":${negative.isLeft},"negative_reason":${reason(negative)},"after_negative":$afterNeg,""" +
                   s""""succeeded":${ok.isRight},"after_ok":$afterOk,"sku2":[$before2,$afterFail2,$afterOk2]}""")
    _         <- Console.printLine(s"""{"probe":"quill_mapped","fails_at_db":${mapped.isLeft},""" +
                   s""""error":${q(mapped.left.toOption.map(_.getMessage.linesIterator.next()).getOrElse(""))}}""")
    _         <- reset(ds)
    naive     <- repo.ordersNPlusOne(100)
    naiveStmts <- statements(ds)
    _         <- reset(ds)
    joined    <- repo.ordersJoined(100)
    joinStmts <- statements(ds)
    inner     <- repo.ordersInnerJoined(100)
    // Время — не по одному холодному прогону: 10 прогревочных пар, затем 15 измеряемых, варианты вперемежку, медиана.
    pairs     <- ZIO.collectAll(List.fill(25)(
                   for
                     a <- timed(repo.ordersNPlusOne(100))
                     b <- timed(repo.ordersJoined(100))
                   yield (a._2, b._2)))
    measured   = pairs.drop(10)
    _         <- Console.printLine(s"""{"probe":"quill_n1","orders":${naive.size},"same_result":${naive == joined},"naive_statements":$naiveStmts,""" +
                   s""""empty_orders":${naive.count(_.lines.isEmpty)},"inner_join_orders":${inner.size},""" +
                   s""""join_statements":$joinStmts,"naive_ms":${"%.1f".format(median(measured.map(_._1)))},"join_ms":${"%.1f".format(median(measured.map(_._2)))}}""")
  yield ()

  def run = program.provide(dataSource, Quill.Postgres.fromNamingStrategy(SnakeCase), Repo.layer)
