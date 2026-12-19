package shop.effects

import scala.concurrent.{Await, ExecutionContext, Future}
import scala.concurrent.duration.*
import scala.util.Try

// Тот же сценарий на Future для контраста: Future запускается при создании и не отменяется.
object FutureScenario:
  given ExecutionContext = ExecutionContext.global

  def reserveAt(l: Ledger, delay: FiniteDuration): Future[String] = Future {
    l.acquired.incrementAndGet()
    try
      Thread.sleep(delay.toMillis)
      l.reserved.incrementAndGet()
      s"reserved after ${delay.toMillis} ms"
    finally l.released.incrementAndGet()
  }

  def settle(): Unit = Thread.sleep(700)

  def main(args: Array[String]): Unit =
    locally {
      // Управляемый ExecutionContext: видно, что Future при создании ставит работу в очередь, а не выполняет её.
      val l = Ledger()
      val queue = java.util.ArrayDeque[Runnable]()
      val manual = new ExecutionContext:
        def execute(r: Runnable): Unit = queue.add(r)
        def reportFailure(t: Throwable): Unit = ()
      val f = Future(l.evaluated.incrementAndGet())(using manual)
      val built = l.evaluated.get
      val queued = queue.size
      def drain(): Unit = while !queue.isEmpty do queue.poll().run()
      drain()
      val reused = f.flatMap(_ => f)(using manual)
      drain()
      println(Report.line("future", "description", l, s""""after_build":$built,"queued_at_creation":$queued,"reused_completed":${reused.isCompleted}"""))
    }
    locally {
      val l = Ledger()
      Await.ready(reserveAt(l, 10.millis), 1.second)
      println(Report.line("future", "success", l))
    }
    locally {
      val l = Ledger()
      val r = Try(Await.result(Future.firstCompletedOf(List(reserveAt(l, 50.millis), reserveAt(l, 500.millis))), 2.seconds))
      settle()
      println(Report.line("future", "race", l, s""""winner":${Report.quote(r.getOrElse("none"))}"""))
    }
    locally {
      val l = Ledger()
      val r = Try(Await.result(reserveAt(l, 500.millis), 100.millis))
      settle()
      println(Report.line("future", "timeout", l, s""""timed_out":${r.failed.toOption.exists(_.isInstanceOf[java.util.concurrent.TimeoutException])}"""))
    }
