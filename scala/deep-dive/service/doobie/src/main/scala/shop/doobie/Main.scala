package shop.doobie

import cats.effect.{IO, IOApp, Resource}
import doobie.*
import doobie.hikari.HikariTransactor
import doobie.implicits.*
import shop.Line

// Проба слоя на Doobie против живого Postgres: строка JSON на опыт. DB_URL — адрес базы.
object Main extends IOApp.Simple:
  val url = sys.env.getOrElse("DB_URL", "jdbc:postgresql://localhost:5432/shop")

  val transactor: Resource[IO, HikariTransactor[IO]] =
    HikariTransactor.newHikariTransactor[IO]("org.postgresql.Driver", url, "postgres", "postgres", scala.concurrent.ExecutionContext.global)

  def q(s: String): String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", " ") + "\""

  def statements(xa: Transactor[IO]): IO[Long] =
    sql"select coalesce(sum(calls), 0)::bigint from pg_stat_statements where (query ilike '%order_lines%' or query ilike '%from orders%') and query not ilike '%pg_stat_statements%'"
      .query[Long].unique.transact(xa)

  def reset(xa: Transactor[IO]): IO[Unit] = sql"select pg_stat_statements_reset()".query[String].option.transact(xa).void

  def median(xs: List[Double]): Double = { val s = xs.sorted; s(s.size / 2) }

  def timed[A](io: IO[A]): IO[(A, Double)] = IO.monotonic.flatMap(t0 => io.flatMap(a => IO.monotonic.map(t1 => (a, (t1 - t0).toNanos / 1e6))))

  def run: IO[Unit] = transactor.use { xa =>
    for
      typo      <- Repo.typo.unique.transact(xa).attempt
      aTypo     <- Repo.typo.analysis.transact(xa).attempt
      aWrong    <- Repo.wrongType.analysis.transact(xa)
      aCorrect  <- Repo.correct.analysis.transact(xa)
      _         <- IO.println(s"""{"probe":"doobie_check","runtime_typo":${q(typo.left.map(_.getMessage.linesIterator.next()).fold(identity, _ => "ok"))},""" +
                     s""""analysis_typo_fails":${aTypo.isLeft},"analysis_wrong_type_errors":${aWrong.alignmentErrors.size},""" +
                     s""""analysis_correct_errors":${aCorrect.alignmentErrors.size}}""")
      before    <- Repo.available("sku-1").transact(xa)
      before2   <- Repo.available("sku-2").transact(xa)
      failed    <- Repo.reserve(List(Line("sku-1", 2, 0), Line("sku-2", 5000, 0))).transact(xa).attempt
      afterFail <- Repo.available("sku-1").transact(xa)
      afterFail2 <- Repo.available("sku-2").transact(xa)
      negative  <- Repo.reserve(List(Line("sku-1", -2, 0))).transact(xa).attempt
      afterNeg  <- Repo.available("sku-1").transact(xa)
      ok        <- Repo.reserve(List(Line("sku-1", 2, 0), Line("sku-2", 3, 0))).transact(xa).attempt
      afterOk   <- Repo.available("sku-1").transact(xa)
      afterOk2  <- Repo.available("sku-2").transact(xa)
      reason     = (r: Either[Throwable, Unit]) => q(r.left.toOption.map(_.getMessage).getOrElse(""))
      _         <- IO.println(s"""{"probe":"doobie_tx","before":$before,"failed":${failed.isLeft},"fail_reason":${reason(failed)},"after_failed":$afterFail,""" +
                     s""""negative_rejected":${negative.isLeft},"negative_reason":${reason(negative)},"after_negative":$afterNeg,""" +
                     s""""succeeded":${ok.isRight},"after_ok":$afterOk,"sku2":[$before2,$afterFail2,$afterOk2]}""")
      _         <- reset(xa)
      naive     <- Repo.ordersNPlusOne(100).transact(xa)
      naiveStmts <- statements(xa)
      _         <- reset(xa)
      joined    <- Repo.ordersJoined(100).transact(xa)
      joinStmts <- statements(xa)
      inner     <- Repo.ordersInnerJoined(100).transact(xa)
      // Время — не по одному холодному прогону: 10 прогревочных пар, затем 15 измеряемых, варианты вперемежку, медиана.
      pairs     <- (for a <- timed(Repo.ordersNPlusOne(100).transact(xa)); b <- timed(Repo.ordersJoined(100).transact(xa)) yield (a._2, b._2)).replicateA(25)
      measured   = pairs.drop(10)
      _         <- IO.println(s"""{"probe":"doobie_n1","orders":${naive.size},"same_result":${naive == joined},"naive_statements":$naiveStmts,""" +
                     s""""empty_orders":${naive.count(_.lines.isEmpty)},"inner_join_orders":${inner.size},""" +
                     s""""join_statements":$joinStmts,"naive_ms":${"%.1f".format(median(measured.map(_._1)))},"join_ms":${"%.1f".format(median(measured.map(_._2)))}}""")
    yield ()
  }
