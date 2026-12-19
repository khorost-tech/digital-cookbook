package shop.effects

import cats.effect.{Deferred, IO, IOApp, Resource}
import cats.syntax.all.*
import scala.concurrent.duration.*

// Сценарий на Cats Effect: склад — ресурс, резерв на складе занимает время и записывается в конце.
// Отчёт снимается через IO(...) после выполнения: IO.as вычисляет аргумент при построении эффекта, а не при запуске.
object CeScenario extends IOApp.Simple:
  def warehouse(l: Ledger): Resource[IO, Unit] =
    Resource.make(IO(l.acquired.incrementAndGet()).void)(_ => IO(l.released.incrementAndGet()).void)

  def reserveAt(l: Ledger, delay: FiniteDuration): IO[String] =
    warehouse(l).use(_ => IO.sleep(delay) *> IO(l.reserved.incrementAndGet()).as(s"reserved after ${delay.toMillis} ms"))

  // Склад, который отказывает через delay: соединение взято и возвращено, резерва нет.
  def failAt(l: Ledger, delay: FiniteDuration): IO[String] =
    warehouse(l).use(_ => IO.sleep(delay) *> IO.raiseError[String](RuntimeException("warehouse down")))

  // Резерв записан сразу, а подтверждение ждёт delay: отмена во время ожидания запись не отменяет.
  def reserveThenConfirm(l: Ledger, delay: FiniteDuration): IO[String] =
    warehouse(l).use(_ => IO(l.reserved.incrementAndGet()) *> IO.sleep(delay).as("confirmed"))

  // Медленная очистка: финализатор ресурса занимает 120 мс.
  def slowRelease(l: Ledger): Resource[IO, Unit] =
    Resource.make(IO(l.acquired.incrementAndGet()).void)(_ => IO.sleep(120.millis) *> IO(l.released.incrementAndGet()).void)

  // Дать проигравшему и отменённому время дойти до записи, если их не остановили.
  val settle: IO[Unit] = IO.sleep(700.millis)

  def run: IO[Unit] =
    val description = IO.delay(Ledger()).flatMap { l =>
      val eff = IO(l.evaluated.incrementAndGet())
      val built = l.evaluated.get
      eff *> eff *> IO(Report.line("ce", "description", l, s""""after_build":$built"""))
    }
    // as в Cats Effect принимает значение, а не вычисление: аргумент считается при построении эффекта.
    val asStrictness = IO.delay(Ledger()).flatMap { l =>
      val eff = IO.unit.as(l.evaluated.incrementAndGet())
      val built = l.evaluated.get
      eff *> IO(Report.line("ce", "as_strictness", l, s""""after_build":$built"""))
    }
    val success = IO.delay(Ledger()).flatMap(l => reserveAt(l, 10.millis) *> IO(Report.line("ce", "success", l)))
    val failure = IO.delay(Ledger()).flatMap { l =>
      warehouse(l).use(_ => IO.raiseError[Unit](RuntimeException("out of stock"))).attempt
        .flatMap(r => IO(Report.line("ce", "failure", l, s""""failed":${r.isLeft}""")))
    }
    val race = IO.delay(Ledger()).flatMap { l =>
      IO.race(reserveAt(l, 50.millis), reserveAt(l, 500.millis)).flatMap(w => settle *> IO(Report.line("ce", "race", l,
        s""""winner":${Report.quote(w.fold(identity, identity))}""")))
    }
    val raceFailFast = IO.delay(Ledger()).flatMap { l =>
      IO.race(failAt(l, 20.millis), reserveAt(l, 200.millis)).attempt.flatMap(r => settle *> IO(Report.line("ce", "race_fail_fast", l,
        s""""result":${Report.quote(r.fold(e => "error: " + e.getMessage, _.fold(identity, identity)))}""")))
    }
    // Порядок зафиксирован: проигравший пишет резерв, сигналит победителю и ждёт бесконечно; победитель стартует по сигналу.
    val raceWrittenLoser = IO.delay(Ledger()).flatMap { l =>
      for
        written <- Deferred[IO, Unit]
        winner   = warehouse(l).use(_ => written.get.as("winner"))
        loser    = warehouse(l).use(_ => IO(l.reserved.incrementAndGet()) *> written.complete(()) *> IO.never[String])
                     .onCancel(IO(l.cancelled.incrementAndGet()).void)
        r       <- IO.race(winner, loser)
        _       <- settle
        line    <- IO(Report.line("ce", "race_written_loser", l, s""""winner":${Report.quote(r.fold(identity, identity))}"""))
      yield line
    }
    val timeoutSlowCleanup = IO.delay(Ledger()).flatMap { l =>
      for
        t0 <- IO.monotonic
        r  <- slowRelease(l).use(_ => IO.sleep(500.millis)).timeout(35.millis).attempt
        t1 <- IO.monotonic
        line <- IO(Report.line("ce", "timeout_slow_cleanup", l,
                  s""""timed_out":${r.left.exists(_.isInstanceOf[java.util.concurrent.TimeoutException])},"returned_after_ms":${(t1 - t0).toMillis}"""))
      yield line
    }
    val timeout = IO.delay(Ledger()).flatMap { l =>
      reserveAt(l, 500.millis).timeout(100.millis).attempt.flatMap(r => settle *> IO(Report.line("ce", "timeout", l,
        s""""timed_out":${r.left.exists(_.isInstanceOf[java.util.concurrent.TimeoutException])}""")))
    }
    def commit(l: Ledger, masked: Boolean): IO[Unit] =
      val body = IO.sleep(200.millis) *> IO(l.committed.incrementAndGet()).void
      if masked then IO.uncancelable(_ => body) else body
    def cancelDuring(name: String, masked: Boolean) = IO.delay(Ledger()).flatMap { l =>
      for
        fiber <- commit(l, masked).start
        _     <- IO.sleep(50.millis)
        t0    <- IO.monotonic
        _     <- fiber.cancel
        t1    <- IO.monotonic
        _     <- settle
        line  <- IO(Report.line("ce", name, l, s""""cancel_waited_ms":${(t1 - t0).toMillis}"""))
      yield line
    }
    List(description, asStrictness, success, failure, race, raceFailFast, raceWrittenLoser, timeout, timeoutSlowCleanup, cancelDuring("cancel_plain", false), cancelDuring("cancel_masked", true))
      .traverse_(_.flatMap(IO.println))
