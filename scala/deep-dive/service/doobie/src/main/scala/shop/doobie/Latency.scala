package shop.doobie

import cats.effect.{IO, IOApp}
import cats.syntax.all.*
import doobie.implicits.*

// Задержка «заказ по номеру» (два запроса: заказ и его строки) через Doobie: серии по Batch вызовов,
// прогрев до устойчивой медианы (не меньше MinRuns серий), затем Measured серий; микросекунды на вызов.
object Latency extends IOApp.Simple:
  val Batch = 500; val MinRuns = 20; val MaxRuns = 80; val Measured = 15

  def run: IO[Unit] = Main.transactor.use { xa =>
    val batch = (1 to Batch).toList.traverse_(i => Repo.findOrder((i % 100 + 1).toLong).transact(xa))
    Bench.measure("doobie", IO.monotonic.flatMap(t0 => batch *> IO.monotonic.map(t1 => (t1 - t0).toNanos.toDouble / Batch / 1000)))
  }

object Bench:
  def median(xs: Seq[Double]): Double = { val s = xs.sorted; s(s.size / 2) }

  def measure(lib: String, once: IO[Double]): IO[Unit] =
    def warm(acc: Vector[Double]): IO[(Vector[Double], String)] =
      if acc.size >= Latency.MaxRuns then IO.pure((acc, "max_runs"))
      else once.flatMap { t =>
        val n = acc :+ t
        val k = n.size
        if k >= Latency.MinRuns && math.abs(median(n.slice(k - 5, k)) - median(n.slice(k - 10, k - 5))) <= 0.03 * median(n.slice(k - 10, k - 5))
        then IO.pure((n, "stable")) else warm(n)
      }
    for
      (w, stop) <- warm(Vector.empty)
      runs      <- once.replicateA(Latency.Measured)
      _         <- IO.println(s"""{"lib":"$lib","us_per_call":${"%.1f".format(median(runs))},"warmup":${w.size},"stop":"$stop"}""")
    yield ()
