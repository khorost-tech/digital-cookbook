package shop.doobie

import cats.effect.{IO, IOApp}
import cats.syntax.all.*
import doobie.free.connection.unit
import doobie.implicits.*
import doobie.util.transactor.{Strategy, Transactor}

// Тот же замер, что Latency, но без транзакции на вызов: Strategy.void не трогает автокоммит, и каждый
// запрос идёт в автокоммите пула — как у Quill без transaction и у голого JDBC.
object LatencyAutocommit extends IOApp.Simple:
  def run: IO[Unit] = Main.transactor.use { xa0 =>
    val xa = Transactor.strategy.set(xa0, Strategy.void.copy(always = unit))
    val batch = (1 to Latency.Batch).toList.traverse_(i => Repo.findOrder((i % 100 + 1).toLong).transact(xa))
    Bench.measure("doobie_autocommit", IO.monotonic.flatMap(t0 => batch *> IO.monotonic.map(t1 => (t1 - t0).toNanos.toDouble / Latency.Batch / 1000)))
  }
