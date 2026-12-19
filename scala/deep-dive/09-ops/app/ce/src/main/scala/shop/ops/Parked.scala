package shop.ops

import cats.effect.{IO, IOApp}
import cats.syntax.all.*

// Живой сервис с файберами, ждущими вечно: сюда посылается SIGUSR1 — Cats Effect печатает дамп файберов в stderr.
object Parked extends IOApp.Simple:
  def waitingForever(i: Int): IO[Unit] = IO.never.flatMap(_ => IO.println(i))

  val run: IO[Unit] = (1 to 5).toList.traverse_(i => waitingForever(i).start) >> IO.println("""{"event":"ready"}""") >> IO.never
