package shop.ops

import cats.effect.{IO, IOApp, Ref}
import retry.*
import retry.RetryPolicies.*
import java.util.concurrent.atomic.AtomicBoolean
import scala.concurrent.duration.*

// Повторы: экспоненциальная пауза, предел попыток, невосстановимая ошибка не повторяется, внешний таймаут режет паузу.
object Retries extends IOApp.Simple:
  final class Transient extends RuntimeException("transient")
  final class Fatal extends RuntimeException("fatal")

  val policy = limitRetries[IO](5).join(exponentialBackoff[IO](20.millis))
  val handler = ResultHandler.retryOnSomeErrors[IO, Unit]({ case _: Transient => true; case _ => false }, (_: Throwable, _: RetryDetails) => IO.unit)

  def failing(e: Throwable, at: Ref[IO, List[Long]]): IO[Unit] =
    IO.monotonic.flatMap(t => at.update(t.toMillis :: _)) >> IO.raiseError(e)

  def attempts(e: Throwable): IO[List[Long]] =
    for
      at <- IO.ref(List.empty[Long])
      _  <- retryingOnErrors(failing(e, at))(policy, handler).attempt
      xs <- at.get
    yield xs.reverse

  // Расчётные задержки политики, без реального ожидания: 5 повторов, затем отказ.
  val computed: IO[(List[Long], Boolean)] =
    def go(status: RetryStatus, acc: List[Long]): IO[(List[Long], Boolean)] =
      policy.decideNextRetry((), status).flatMap {
        case PolicyDecision.DelayAndRetry(d) if acc.size < 10 => go(status.addRetry(d), d.toMillis :: acc)
        case PolicyDecision.DelayAndRetry(_)                  => IO.pure((acc.reverse, false))
        case PolicyDecision.GiveUp                            => IO.pure((acc.reverse, true))
      }
    go(RetryStatus.NoRetriesYet, Nil)

  // Дедлайн во время активного вызова на 1 с: вошло ли тело, дошло ли до конца, когда вернулось управление, каков исход.
  def deadline(body: (AtomicBoolean, AtomicBoolean) => IO[Unit]): IO[String] =
    for
      in   <- IO(AtomicBoolean(false))
      done <- IO(AtomicBoolean(false))
      t0 <- IO.monotonic
      r  <- body(in, done).timeout(200.millis).attempt
      t1 <- IO.monotonic
      _  <- IO.sleep(1200.millis)
    yield s"""{"entered":${in.get},"elapsed_ms":${(t1 - t0).toMillis},"finished":${done.get},"error":"${r.left.toOption.map(_.getClass.getSimpleName).getOrElse("none")}"}"""

  val run: IO[Unit] =
    for
      slp <- deadline((i, d) => IO(i.set(true)) >> IO.sleep(1.second) >> IO(d.set(true)))
      blk <- deadline((i, d) => IO.blocking { i.set(true); Thread.sleep(1000); d.set(true) })
      irp <- deadline((i, d) => IO.interruptible { i.set(true); Thread.sleep(1000); d.set(true) })
      cmp <- computed
      tr <- attempts(Transient())
      fa <- attempts(Fatal())
      at <- IO.ref(List.empty[Long])
      long = limitRetries[IO](100).join(constantDelay[IO](100.millis))
      t0 <- IO.monotonic
      r  <- retryingOnErrors(failing(Transient(), at))(long, handler).timeout(350.millis).attempt
      t1 <- IO.monotonic
      n  <- at.get.map(_.size)
      gaps = tr.zip(tr.tail).map((a, b) => b - a)
      _ <- IO.println(s"""{"probe":"retry_ce","transient_attempts":${tr.size},"gaps_ms":[${gaps.mkString(",")}],"fatal_attempts":${fa.size},"timeout_attempts":$n,"timeout_elapsed_ms":${(t1 - t0).toMillis},"timeout_error":"${r.left.toOption.map(_.getClass.getSimpleName).getOrElse("none")}","computed_ms":[${cmp._1.mkString(",")}],"gives_up":${cmp._2},"active":{"sleep":$slp,"blocking":$blk,"interruptible":$irp}}""")
    yield ()
