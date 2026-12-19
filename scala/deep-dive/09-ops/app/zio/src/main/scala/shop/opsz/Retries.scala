package shop.opsz

import zio.*

// То же на ZIO: Schedule — значение; ошибка в типе позволяет отделить восстановимую от невосстановимой.
object Retries extends ZIOAppDefault:
  enum Err:
    case Transient, Fatal

  val policy = (Schedule.exponential(20.millis) && Schedule.recurs(5)).whileInput[Err](_ == Err.Transient)

  def nowMs = Clock.nanoTime.map(_ / 1000000)
  def failing(e: Err, at: Ref[List[Long]]): IO[Err, Unit] = nowMs.flatMap(t => at.update(t :: _)) *> ZIO.fail(e)

  def attempts(e: Err): UIO[List[Long]] =
    for
      at <- Ref.make(List.empty[Long])
      _  <- failing(e, at).retry(policy).either
      xs <- at.get
    yield xs.reverse

  // Фактические паузы расписания без ожидания: интервалы из Decision.Continue; Decision.Done — конец серии.
  val computed: UIO[(List[Long], Boolean)] =
    def go(now: java.time.OffsetDateTime, st: policy.State, acc: List[Long]): UIO[(List[Long], Boolean)] =
      policy.step(now, Err.Transient, st).flatMap {
        case (next, _, Schedule.Decision.Continue(iv)) if acc.size < 10 =>
          go(iv.start, next, java.time.Duration.between(now, iv.start).toMillis :: acc)
        case (_, _, Schedule.Decision.Continue(_)) => ZIO.succeed((acc.reverse, false))
        case (_, _, Schedule.Decision.Done)        => ZIO.succeed((acc.reverse, true))
      }
    Clock.currentDateTime.flatMap(go(_, policy.initial, Nil))

  // Дедлайн во время активного вызова на 1 с: вошло ли тело, дошло ли до конца, когда вернулось управление, каков исход.
  type Flag = java.util.concurrent.atomic.AtomicBoolean
  def deadline(body: (Flag, Flag) => Task[Unit]): UIO[String] =
    for
      in   <- ZIO.succeed(new Flag(false))
      done <- ZIO.succeed(new Flag(false))
      t0 <- nowMs
      r  <- body(in, done).timeout(200.millis).either
      t1 <- nowMs
      _  <- ZIO.sleep(1200.millis)
    yield s"""{"entered":${in.get},"elapsed_ms":${t1 - t0},"finished":${done.get},"result":"${r.fold(_ => "error", _.fold("none")(_ => "value"))}"}"""

  def run =
    for
      slp <- deadline((i, d) => ZIO.succeed(i.set(true)) *> ZIO.sleep(1.second) *> ZIO.succeed(d.set(true)))
      blk <- deadline((i, d) => ZIO.attemptBlocking { i.set(true); Thread.sleep(1000); d.set(true) })
      irp <- deadline((i, d) => ZIO.attemptBlockingInterrupt { i.set(true); Thread.sleep(1000); d.set(true) })
      cmp <- computed
      tr <- attempts(Err.Transient)
      fa <- attempts(Err.Fatal)
      at <- Ref.make(List.empty[Long])
      t0 <- nowMs
      r  <- failing(Err.Transient, at).retry(Schedule.spaced(100.millis) && Schedule.recurs(100)).timeout(350.millis).either
      t1 <- nowMs
      n  <- at.get.map(_.size)
      gaps = tr.zip(tr.tail).map((a, b) => b - a)
      _ <- Console.printLine(s"""{"probe":"retry_zio","transient_attempts":${tr.size},"gaps_ms":[${gaps.mkString(",")}],"fatal_attempts":${fa.size},"timeout_attempts":$n,"timeout_elapsed_ms":${t1 - t0},"timeout_result":"${r.fold(_ => "error", _.fold("none")(_ => "value"))}","computed_ms":[${cmp._1.mkString(",")}],"gives_up":${cmp._2},"active":{"sleep":$slp,"blocking":$blk,"interruptible":$irp}}""")
    yield ()
