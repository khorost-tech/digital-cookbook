package shop.quill

import io.getquill.SnakeCase
import io.getquill.jdbczio.Quill
import zio.*

// Задержка «заказ по номеру» через Quill — по той же схеме, что shop.doobie.Latency.
object Latency extends ZIOAppDefault:
  val Batch = 500; val MinRuns = 20; val MaxRuns = 80; val Measured = 15

  def median(xs: Seq[Double]): Double = { val s = xs.sorted; s(s.size / 2) }

  val program = ZIO.serviceWithZIO[Repo] { repo =>
    val once = Clock.nanoTime.flatMap(t0 =>
      ZIO.foreachDiscard(1 to Batch)(i => repo.findOrder((i % 100 + 1).toLong)) *> Clock.nanoTime.map(t1 => (t1 - t0).toDouble / Batch / 1000))
    def warm(acc: Vector[Double]): IO[java.sql.SQLException, (Vector[Double], String)] =
      if acc.size >= MaxRuns then ZIO.succeed((acc, "max_runs"))
      else once.flatMap { t =>
        val n = acc :+ t
        val k = n.size
        if k >= MinRuns && math.abs(median(n.slice(k - 5, k)) - median(n.slice(k - 10, k - 5))) <= 0.03 * median(n.slice(k - 10, k - 5))
        then ZIO.succeed((n, "stable")) else warm(n)
      }
    for
      (w, stop) <- warm(Vector.empty)
      runs      <- ZIO.collectAll(List.fill(Measured)(once))
      _         <- Console.printLine(s"""{"lib":"quill","us_per_call":${"%.1f".format(median(runs))},"warmup":${w.size},"stop":"$stop"}""").orDie
    yield ()
  }

  def run = program.provide(Main.dataSource, Quill.Postgres.fromNamingStrategy(SnakeCase), Repo.layer)
