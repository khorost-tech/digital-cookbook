package shop.effects

import zio.*

// Тот же сценарий на ZIO: склад — ресурс в Scope, ошибки и прерывание — средствами ZIO.
object ZioScenario extends ZIOAppDefault:
  def warehouse(l: Ledger): ZIO[Scope, Nothing, Unit] =
    ZIO.acquireRelease(ZIO.succeed(l.acquired.incrementAndGet()).unit)(_ => ZIO.succeed(l.released.incrementAndGet()))

  def reserveAt(l: Ledger, delay: Duration): UIO[String] =
    ZIO.scoped(warehouse(l) *> ZIO.sleep(delay) *> ZIO.succeed(l.reserved.incrementAndGet()).as(s"reserved after ${delay.toMillis} ms"))

  def failAt(l: Ledger, delay: Duration): IO[String, String] =
    ZIO.scoped(warehouse(l) *> ZIO.sleep(delay) *> ZIO.fail("warehouse down"))

  def reserveThenConfirm(l: Ledger, delay: Duration): UIO[String] =
    ZIO.scoped(warehouse(l) *> ZIO.succeed(l.reserved.incrementAndGet()) *> ZIO.sleep(delay).as("confirmed"))

  def slowRelease(l: Ledger): ZIO[Scope, Nothing, Unit] =
    ZIO.acquireRelease(ZIO.succeed(l.acquired.incrementAndGet()).unit)(_ => ZIO.sleep(120.millis) *> ZIO.succeed(l.released.incrementAndGet()))

  enum ReserveError:
    case OutOfStock, WarehouseDown

  val settle: UIO[Unit] = ZIO.sleep(700.millis)

  def run =
    val description = ZIO.succeed(Ledger()).flatMap { l =>
      val eff = ZIO.succeed(l.evaluated.incrementAndGet())
      val built = l.evaluated.get
      (eff *> eff).as(Report.line("zio", "description", l, s""""after_build":$built"""))
    }
    // as в ZIO принимает аргумент по имени: он вычисляется при выполнении эффекта.
    val asStrictness = ZIO.succeed(Ledger()).flatMap { l =>
      val eff = ZIO.unit.as(l.evaluated.incrementAndGet())
      val built = l.evaluated.get
      eff *> ZIO.succeed(Report.line("zio", "as_strictness", l, s""""after_build":$built"""))
    }
    val success = ZIO.succeed(Ledger()).flatMap(l => reserveAt(l, 10.millis).as(Report.line("zio", "success", l)))
    val failure = ZIO.succeed(Ledger()).flatMap { l =>
      ZIO.scoped(warehouse(l) *> ZIO.fail("out of stock")).either
        .map(r => Report.line("zio", "failure", l, s""""failed":${r.isLeft}"""))
    }
    val race = ZIO.succeed(Ledger()).flatMap { l =>
      reserveAt(l, 50.millis).race(reserveAt(l, 500.millis)).flatMap(w => settle.as(Report.line("zio", "race", l,
        s""""winner":${Report.quote(w)}""")))
    }
    // race ждёт первого успеха, raceFirst — первого исхода, в том числе ошибки.
    val raceFailFast = ZIO.succeed(Ledger()).flatMap { l =>
      failAt(l, 20.millis).race(reserveAt(l, 200.millis)).either.flatMap(r => settle.as(Report.line("zio", "race_fail_fast", l,
        s""""result":${Report.quote(r.fold("error: " + _, identity))}""")))
    }
    val raceFirstFailFast = ZIO.succeed(Ledger()).flatMap { l =>
      failAt(l, 20.millis).raceFirst(reserveAt(l, 200.millis)).either.flatMap(r => settle.as(Report.line("zio", "race_first_fail_fast", l,
        s""""result":${Report.quote(r.fold("error: " + _, identity))}""")))
    }
    val raceWrittenLoser = ZIO.succeed(Ledger()).flatMap { l =>
      for
        written <- Promise.make[Nothing, Unit]
        winner   = ZIO.scoped(warehouse(l) *> written.await.as("winner"))
        loser    = ZIO.scoped(warehouse(l) *> ZIO.succeed(l.reserved.incrementAndGet()) *> written.succeed(()) *> ZIO.never)
                     .onInterrupt(ZIO.succeed(l.cancelled.incrementAndGet()))
        r       <- winner.race(loser)
        _       <- settle
      yield Report.line("zio", "race_written_loser", l, s""""winner":${Report.quote(r)}""")
    }
    val timeoutSlowCleanup = ZIO.succeed(Ledger()).flatMap { l =>
      for
        t0 <- Clock.nanoTime
        r  <- ZIO.scoped(slowRelease(l) *> ZIO.sleep(500.millis)).timeout(35.millis)
        t1 <- Clock.nanoTime
      yield Report.line("zio", "timeout_slow_cleanup", l, s""""timed_out":${r.isEmpty},"returned_after_ms":${(t1 - t0) / 1_000_000}""")
    }
    // UIO исключает типизированную ошибку, но не дефект: die и MatchError неполного catchAll видны в Exit.
    def causeOf(exit: Exit[Any, Any]): String = exit match
      case Exit.Success(_) => "success"
      case Exit.Failure(c) =>
        c.dieOption.map(t => "die " + t.getClass.getSimpleName).orElse(c.failureOption.map(e => "fail " + e)).getOrElse(
          if c.isInterrupted then "interrupt" else "other")
    val defects = ZIO.succeed(Ledger()).flatMap { l =>
      val task: UIO[Unit] = ZIO.die(IllegalStateException("broken invariant"))
      val partial: UIO[Unit] = (ZIO.fail(ReserveError.WarehouseDown): IO[ReserveError, Unit]).catchAll {
        case ReserveError.OutOfStock => ZIO.unit
      }
      // Составная причина: бизнес-ошибка в теле и дефект при освобождении ресурса — Cause.Then с Fail и Die.
      val composite: IO[ReserveError, Unit] =
        ZIO.scoped(ZIO.acquireRelease(ZIO.unit)(_ => ZIO.die(IllegalStateException("release failed"))) *> ZIO.fail(ReserveError.OutOfStock))
      for
        e1 <- task.exit
        e2 <- partial.exit
        e3 <- composite.exit
        full = e3 match
          case Exit.Failure(c) => s""""composite_failures":${c.failures.map(f => Report.quote(f.toString)).mkString("[", ",", "]")},""" +
            s""""composite_defects":${c.defects.map(d => Report.quote(d.getClass.getSimpleName)).mkString("[", ",", "]")},""" +
            s""""composite_is_then":${c.isInstanceOf[Cause.Then[?]]}"""
          case _ => """"composite_failures":[],"composite_defects":[],"composite_is_then":false"""
      yield Report.line("zio", "defects", l, s""""uio_die":${Report.quote(causeOf(e1))},"partial_catch":${Report.quote(causeOf(e2))},""" +
        s""""composite_simple":${Report.quote(causeOf(e3))},$full""")
    }
    val timeout = ZIO.succeed(Ledger()).flatMap { l =>
      reserveAt(l, 500.millis).timeout(100.millis).flatMap(r => settle.as(Report.line("zio", "timeout", l,
        s""""timed_out":${r.isEmpty}""")))
    }
    def commit(l: Ledger, masked: Boolean): UIO[Unit] =
      val body = ZIO.sleep(200.millis) *> ZIO.succeed(l.committed.incrementAndGet()).unit
      if masked then body.uninterruptible else body
    def cancelDuring(name: String, masked: Boolean) = ZIO.succeed(Ledger()).flatMap { l =>
      for
        fiber <- commit(l, masked).fork
        _     <- ZIO.sleep(50.millis)
        t0    <- Clock.nanoTime
        _     <- fiber.interrupt
        t1    <- Clock.nanoTime
        _     <- settle
      yield Report.line("zio", name, l, s""""cancel_waited_ms":${(t1 - t0) / 1_000_000}""")
    }
    ZIO.foreachDiscard(List(description, asStrictness, success, failure, race, raceFailFast, raceFirstFailFast, raceWrittenLoser, timeout,
      timeoutSlowCleanup, defects, cancelDuring("cancel_plain", false), cancelDuring("cancel_masked", true)))(
      _.flatMap(Console.printLine(_)))
