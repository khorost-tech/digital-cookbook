package shop.opsz

import zio.*

// То же на ZIO: Thread.sleep в ZIO.succeed против ZIO.attemptBlocking и ZIO.sleep.
object Starve extends ZIOAppDefault:
  val Workers = java.lang.Runtime.getRuntime.availableProcessors * 2
  val Calls = 40

  val nowMs: UIO[Long] = Clock.nanoTime.map(_ / 1000000)

  def probe(mode: String, block: UIO[Unit]): UIO[Unit] =
    for
      t0   <- nowMs
      load <- ZIO.foreach(List.fill(Workers)(()))(_ => block.repeatN(Calls - 1).fork)
      done <- ZIO.foreachDiscard(load)(_.join).fork
      seen <- nowMs.flatMap(t => Ref.make(List(t)))
      _    <- (ZIO.sleep(10.millis) *> nowMs.flatMap(t => seen.update(t :: _))).forever.race(done.join)
      t1   <- nowMs
      s    <- seen.get.map(xs => (t1 :: xs).reverse)
      gap = s.zip(s.tail).map((a, b) => b - a).max
      _ <- Console.printLine(s"""{"probe":"starve_zio","mode":"$mode","workers":$Workers,"calls":$Calls,"timer_fires":${s.size - 2},"max_gap_ms":$gap,"total_ms":${t1 - t0}}""").orDie
    yield ()

  def run =
    probe("sleep", ZIO.sleep(50.millis)) *>
      probe("blocking", ZIO.attemptBlocking(Thread.sleep(50)).orDie) *>
      probe("delay", ZIO.succeed(Thread.sleep(50)))
