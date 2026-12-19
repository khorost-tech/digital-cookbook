package shop.ops

import cats.effect.{IO, IOApp}
import cats.syntax.all.*
import scala.concurrent.duration.*

// Блокирующий вызов на вычислительном пуле: Thread.sleep в IO(...) против IO.blocking и против IO.sleep.
// Нагрузка конечна: Workers файберов по Calls вызовов на 50 мс. Рядом — таймер на 10 мс: наибольший разрыв между его срабатываниями.
object Starve extends IOApp.Simple:
  val Workers = Runtime.getRuntime.availableProcessors * 2
  val Calls = 40

  def probe(mode: String, block: IO[Unit]): IO[Unit] =
    for
      t0   <- IO.monotonic
      load <- block.replicateA_(Calls).start.replicateA(Workers)
      done <- load.traverse_(_.join.void).start
      seen <- IO.ref(List(t0.toMillis))
      _    <- (IO.sleep(10.millis) >> IO.monotonic.flatMap(t => seen.update(t.toMillis :: _))).foreverM.race(done.join).void
      t1   <- IO.monotonic
      s    <- seen.get.map(xs => (t1.toMillis :: xs).reverse)
      gap = s.zip(s.tail).map((a, b) => b - a).max
      _ <- IO.println(s"""{"probe":"starve_ce","mode":"$mode","workers":$Workers,"calls":$Calls,"timer_fires":${s.size - 2},"max_gap_ms":$gap,"total_ms":${(t1 - t0).toMillis}}""")
    yield ()

  val run: IO[Unit] =
    IO.sleep(200.millis) >> probe("sleep", IO.sleep(50.millis)) >>
      probe("blocking", IO.blocking(Thread.sleep(50))) >>
      probe("delay", IO(Thread.sleep(50)))
