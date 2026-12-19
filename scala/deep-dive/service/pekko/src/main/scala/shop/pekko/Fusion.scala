package shop.pekko

import org.apache.pekko.actor.typed.ActorSystem
import org.apache.pekko.actor.typed.scaladsl.Behaviors
import org.apache.pekko.stream.scaladsl.{Sink, Source}
import scala.concurrent.{Await, Future}
import scala.concurrent.duration.*

// Слияние стадий против асинхронных границ. Четыре стадии map подряд — слитно (одна стадия исполнения, один поток)
// или с .async после каждой (каждая — свой актор, между ними буферы и обмен сигналами спроса).
//   cheap — стадия прибавляет число: дорог только обмен между стадиями;
//   heavy — стадия считает ~40 мкс: границы дают конвейер на нескольких ядрах.
// Каждая серия проверяет объём работы: число элементов на выходе и свёртку acc * 31 + x, чувствительную к порядку,
// против той же свёртки простого цикла; full_work — все серии совпали. Одна сумма не заменяет счётчик: лишний 0 в начале
// потока её не меняет.
// Прогрев до устойчивой медианы (не меньше MinRuns серий), затем Measured серий; элементы в секунду.
// Для тяжёлых ещё два режима: одна стадия mapAsync(4), которая делает работу всех четырёх, — с Future.successful(work(x))
// (работа идёт синхронно в самой стадии) и с Future(work(x)) на диспетчере системы (работа уходит в пул).
//   java -cp ... shop.pekko.Fusion <cheap|heavy> <fused|async|mapasync_successful|mapasync_future>
object Fusion:
  val MinRuns = 20; val MaxRuns = 80; val Measured = 15

  def median(xs: Seq[Double]): Double = { val s = xs.sorted; s(s.size / 2) }

  // Работа без выделения памяти, которую JIT не может выбросить: результат идёт дальше по потоку.
  def spin(x: Long): Long =
    var h = x; var i = 0
    while i < 300000 do { h = h * 6364136223846793005L + 1442695040888963407L; i += 1 }
    h

  def main(args: Array[String]): Unit =
    val (kind, mode) = (args(0), args(1))
    val elements = if kind == "cheap" then 1_000_000 else 4_000
    given system: ActorSystem[Nothing] = ActorSystem(Behaviors.empty, "fusion")
    val step: (Long, Int) => Long = if kind == "cheap" then (x, k) => x + k else (x, _) => spin(x)
    val ec = system.executionContext
    def all(x: Long): Long = (1 to 4).foldLeft(x)((acc, k) => step(acc, k))
    def pipeline = mode match
      case "mapasync_successful" => Source(1 to elements).map(_.toLong).mapAsync(4)(x => Future.successful(all(x)))
      case "mapasync_future"     => Source(1 to elements).map(_.toLong).mapAsync(4)(x => Future(all(x))(using ec))
      case _ => (1 to 4).foldLeft(Source(1 to elements).map(_.toLong)) { (s, k) =>
        val next = s.map(step(_, k))
        if mode == "async" then next.async else next
      }
    val expected = (1 to elements).foldLeft(0L)((acc, i) => acc * 31 + all(i.toLong))
    // Контроль самой суммы: поток без первого элемента дал бы другое значение.
    val withoutFirst = (2 to elements).foldLeft(0L)((acc, i) => acc * 31 + all(i.toLong))
    var fullWork = true
    def once(): Double =
      val t0 = System.nanoTime()
      var count = 0L   // свёртка исполняется в одной стадии; запись видна после завершения Future
      val got = Await.result(pipeline.runWith(Sink.fold(0L) { (acc, x) => count += 1; acc * 31 + x }), 2.minutes)
      val rate = elements / ((System.nanoTime() - t0) / 1e9)
      if got != expected || count != elements then fullWork = false
      rate
    val warm = scala.collection.mutable.ArrayBuffer.empty[Double]
    var stop = "max_runs"
    while warm.size < MaxRuns && stop == "max_runs" do
      warm += once()
      val n = warm.size
      if n >= MinRuns then
        val prev = median(warm.slice(n - 10, n - 5).toSeq)
        if math.abs(median(warm.slice(n - 5, n).toSeq) - prev) <= 0.03 * prev then stop = "stable"
    val runs = (1 to Measured).map(_ => once())
    println(s"""{"kind":"$kind","mode":"$mode","per_s":${"%.0f".format(median(runs))},"warmup":${warm.size},"stop":"$stop","full_work":$fullWork,"checksum_detects_loss":${withoutFirst != expected}}""")
    system.terminate()
    Await.result(system.whenTerminated, 30.seconds)
