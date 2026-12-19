package shop.ops

import cats.effect.{IO, IOApp}
import scala.concurrent.duration.*

// Трассировка Cats Effect: режим задаётся -Dcats.effect.tracing.mode. Ошибка после асинхронной границы и цена flatMap.
object Traced extends IOApp.Simple:
  def stepOne: IO[Int] = IO.pure(1).flatMap(n => stepTwo.map(_ + n))
  def stepTwo: IO[Int] = IO.sleep(1.milli).flatMap(_ => stepThree)
  def stepThree: IO[Int] = IO.raiseError(RuntimeException("boom"))

  def loop(n: Int, acc: Long): IO[Long] = if n == 0 then IO.pure(acc) else IO(acc + n).flatMap(loop(n - 1, _))

  val run: IO[Unit] =
    for
      e <- stepOne.attempt.map(_.left.toOption.get)
      frames = e.getStackTrace.map(_.getMethodName).toList
      user = List("stepOne", "stepTwo", "stepThree").filter(n => frames.exists(_.contains(n)))
      _ <- loop(2_000_000, 0).replicateA_(10)
      ms <- (1 to 5).toList.foldLeft(IO.pure(List.empty[Long])) { (acc, _) =>
        acc.flatMap(xs => IO.monotonic.flatMap(a => loop(2_000_000, 0) >> IO.monotonic.map(b => (b - a).toMillis :: xs)))
      }
      mode = sys.props.getOrElse("cats.effect.tracing.mode", "default")
      _ <- IO.println(s"""{"probe":"traced","mode":"$mode","user_frames":[${user.map("\"" + _ + "\"").mkString(",")}],"stack_len":${frames.size},"median_ms":${ms.sorted.apply(2)}}""")
    yield ()
