package shop.effects

import cats.effect.IO
import cats.effect.std.Queue as CeQueue
import cats.effect.unsafe.implicits.global
import cats.syntax.all.*
import java.lang.management.ManagementFactory
import java.util.concurrent.{ArrayBlockingQueue, CountDownLatch}
import scala.concurrent.duration.*
import zio.{Queue as ZQueue, Runtime, Unsafe, ZIO}

// Цена конкурентности в трёх сценариях: пакет из Tasks пустых задач (запуск всех, затем ожидание всех; время пакета
// делится на число задач), RoundTrips обменов значением через две очереди на один элемент (обе стороны — задачи
// одного рантайма), память на спящую задачу.
//   java -cp ... shop.effects.Cost <ce|zio|virtual|platform|mixed>
// Каждый замер — прогрев до устойчивой медианы (не меньше MIN_RUNS повторов), затем MEASURED повторов.
object Cost:
  val Tasks = 100_000
  val PlatformTasks = 10_000
  val RoundTrips = 20_000
  val Sleepers = 100_000
  val Window = 5; val MinRuns = 40; val MaxRuns = 120; val Measured = 15; val Stable = 0.03

  def ce[A](io: IO[A]): A = io.unsafeRunSync()
  def zio[A](z: ZIO[Any, Throwable, A]): A = Unsafe.unsafe(implicit u => Runtime.default.unsafe.run(z).getOrThrow())

  def median(xs: Seq[Long]): Long = { val s = xs.sorted; s(s.size / 2) }

  // Возвращает (медиана нс на единицу работы, число прогревочных повторов, причина остановки).
  def measure(units: Int)(body: => Unit): (Double, Int, String) =
    val warm = scala.collection.mutable.ArrayBuffer.empty[Long]
    var stop = "max_runs"
    while warm.size < MaxRuns && stop == "max_runs" do
      val t0 = System.nanoTime(); body; warm += System.nanoTime() - t0
      val n = warm.size
      if n >= MinRuns then
        val last = median(warm.slice(n - Window, n).toSeq); val prev = median(warm.slice(n - 2 * Window, n - Window).toSeq)
        if math.abs(last - prev) <= Stable * prev then stop = "stable"
    val runs = (1 to Measured).map { _ => val t0 = System.nanoTime(); body; System.nanoTime() - t0 }
    (median(runs).toDouble / units, warm.size, stop)

  def spawnJoin(runtime: String): () => Unit = runtime match
    case "ce" => () => ce(List.fill(Tasks)(IO.unit.start).sequence.flatMap(_.traverse_(_.join)))
    case "zio" => () => zio(ZIO.foreach(1 to Tasks)(_ => ZIO.unit.fork).flatMap(ZIO.foreachDiscard(_)(_.join)))
    case "virtual" => () => (1 to Tasks).map(_ => Thread.ofVirtual().start(() => ())).foreach(_.join())
    case "platform" => () => (1 to PlatformTasks).map(_ => Thread.ofPlatform().start(() => ())).foreach(_.join())

  def pingPong(runtime: String): () => Unit = runtime match
    case "ce" => () => ce(for
        a <- CeQueue.bounded[IO, Int](1); b <- CeQueue.bounded[IO, Int](1)
        echo <- (a.take.flatMap(b.offer)).replicateA_(RoundTrips).start
        _ <- (a.offer(1) *> b.take).replicateA_(RoundTrips)
        _ <- echo.join
      yield ())
    case "zio" => () => zio(for
        a <- ZQueue.bounded[Int](1); b <- ZQueue.bounded[Int](1)
        echo <- a.take.flatMap(b.offer).repeatN(RoundTrips - 1).fork
        _ <- (a.offer(1) *> b.take).repeatN(RoundTrips - 1)
        _ <- echo.join
      yield ())
    // Смешанный обмен: одна сторона — платформенный поток, другая — виртуальный. Схема та же, что у остальных:
    // обе стороны запускаются отдельно, вызывающий поток замера только ждёт.
    case "mixed" => () =>
      val a = ArrayBlockingQueue[Integer](1); val b = ArrayBlockingQueue[Integer](1)
      val echo = Thread.ofVirtual().start(() => { var i = 0; while i < RoundTrips do { b.put(a.take()); i += 1 } })
      val ping = Thread.ofPlatform().start(() => { var i = 0; while i < RoundTrips do { a.put(1); b.take(); i += 1 } })
      ping.join(); echo.join()
    // Обе стороны обмена — потоки одного вида: вызывающий поток замера только запускает их и ждёт.
    case "virtual" | "platform" => () =>
      val a = ArrayBlockingQueue[Integer](1); val b = ArrayBlockingQueue[Integer](1)
      def builder = if runtime == "virtual" then Thread.ofVirtual() else Thread.ofPlatform()
      val echo = builder.start(() => { var i = 0; while i < RoundTrips do { b.put(a.take()); i += 1 } })
      val ping = builder.start(() => { var i = 0; while i < RoundTrips do { a.put(1); b.take(); i += 1 } })
      ping.join(); echo.join()

  def heapUsed(): Long =
    System.gc(); System.gc(); Thread.sleep(200)
    ManagementFactory.getMemoryMXBean.getHeapMemoryUsage.getUsed

  // Память на спящую задачу: разница кучи после сборки мусора до и после запуска Sleepers задач, спящих минуту.
  def sleeperBytes(runtime: String): Double =
    val before = heapUsed()
    val after = runtime match
      case "ce" => ce(for
          fibers <- List.fill(Sleepers)(IO.sleep(60.seconds).start).sequence
          _ <- IO.sleep(500.millis)
          used <- IO.blocking(heapUsed())
          _ <- fibers.traverse_(_.cancel)
        yield used)
      case "zio" => zio(for
          fibers <- ZIO.foreach(1 to Sleepers)(_ => ZIO.sleep(_root_.zio.Duration.fromSeconds(60)).fork)
          _ <- ZIO.sleep(_root_.zio.Duration.fromMillis(500))
          used <- ZIO.attemptBlocking(heapUsed())
          _ <- ZIO.foreachDiscard(fibers)(_.interrupt)
        yield used)
      case "virtual" =>
        val started = CountDownLatch(Sleepers)
        val threads = (1 to Sleepers).map(_ => Thread.ofVirtual().start(() => { started.countDown(); try Thread.sleep(60_000) catch case _: InterruptedException => () }))
        started.await(); Thread.sleep(500)
        val used = heapUsed()
        threads.foreach(_.interrupt()); threads.foreach(_.join())
        used
    (after - before).toDouble / Sleepers

  def main(args: Array[String]): Unit =
    val runtime = args(0)
    if runtime == "mixed" then
      val (ping, pw, ps) = measure(RoundTrips)(pingPong(runtime)())
      println(s"""{"runtime":"mixed","round_trip_ns":${"%.1f".format(ping)},"ping_warmup":$pw,"ping_stop":"$ps"}""")
      return
    val units = if runtime == "platform" then PlatformTasks else Tasks
    val (spawn, sw, ss) = measure(units)(spawnJoin(runtime)())
    val (ping, pw, ps) = measure(RoundTrips)(pingPong(runtime)())
    val mem = if runtime == "platform" then "null" else "%.0f".format(List.fill(3)(sleeperBytes(runtime)).sorted.apply(1))
    println(s"""{"runtime":"$runtime","spawn_join_ns":${"%.1f".format(spawn)},"spawn_warmup":$sw,"spawn_stop":"$ss","spawn_units":$units,""" +
      s""""round_trip_ns":${"%.1f".format(ping)},"ping_warmup":$pw,"ping_stop":"$ps","sleeper_bytes":$mem}""")
