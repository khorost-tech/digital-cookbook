package shop.ops

import cats.effect.{IO, IOApp, Ref, Resource}
import cats.effect.std.Supervisor
import scala.concurrent.duration.*

// Судьба дочернего файбера после отмены родителя: .start — не связан с родителем; background и Supervisor — связаны.
object Leak extends IOApp.Simple:
  def ticker(n: Ref[IO, Long]): IO[Unit] = (n.update(_ + 1) >> IO.sleep(5.millis)).foreverM

  def afterParent(parent: Ref[IO, Long] => IO[Unit]): IO[(Long, Long)] =
    for
      n <- Ref.of[IO, Long](0)
      f <- parent(n).start
      _ <- IO.sleep(100.millis)
      _ <- f.cancel
      a <- n.get
      _ <- IO.sleep(300.millis)
      b <- n.get
    yield (a, b)

  val run: IO[Unit] =
    for
      raw  <- afterParent(n => ticker(n).start >> IO.never)
      bg   <- afterParent(n => ticker(n).background.use(_ => IO.never))
      sup  <- afterParent(n => Supervisor[IO].use(s => s.supervise(ticker(n)) >> IO.never))
      _ <- IO.println(s"""{"probe":"leak_ce","start":{"at_cancel":${raw._1},"later":${raw._2}},"background":{"at_cancel":${bg._1},"later":${bg._2}},"supervisor":{"at_cancel":${sup._1},"later":${sup._2}}}""")
    yield ()
