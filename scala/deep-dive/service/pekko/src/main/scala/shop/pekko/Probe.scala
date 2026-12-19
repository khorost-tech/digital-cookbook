package shop.pekko

import java.util.concurrent.CountDownLatch
import java.util.concurrent.atomic.{AtomicInteger, AtomicLong}
import org.apache.pekko.actor.typed.scaladsl.Behaviors
import org.apache.pekko.actor.typed.scaladsl.AskPattern.*
import org.apache.pekko.actor.typed.{ActorRef, ActorSystem, Behavior, SupervisorStrategy, Terminated}
import org.apache.pekko.stream.scaladsl.{Keep, RestartSource, Sink, Source}
import org.apache.pekko.stream.{ActorAttributes, OverflowStrategy, QueueOfferResult, RestartSettings, Supervision}
import org.apache.pekko.util.Timeout
import scala.concurrent.duration.*
import scala.concurrent.{Await, ExecutionContext, Future, Promise}
import scala.util.Try

// Проба статьи 6: обратное давление в стримах против почтового ящика актора, отказы в стримах и в акторах.
// Строка JSON на опыт.
object Probe:
  given system: ActorSystem[Nothing] = ActorSystem(Behaviors.empty, "probe")
  given ExecutionContext = system.executionContext

  def await[A](f: Future[A], d: FiniteDuration = 30.seconds): A = Await.result(f, d)

  // Быстрый источник, медленный потребитель (1 элемент в мс): сколько элементов «в пути» между ними.
  // fused — источник и потребитель в одной стадии исполнения; async — граница между ними (входной буфер по умолчанию 16);
  // buffered — граница и явный буфер на 1000 элементов с обратным давлением.
  def inFlight(mode: String): (Long, Long) =
    val emitted = AtomicLong(); val consumed = AtomicLong(); val peak = AtomicLong()
    val base = Source.fromIterator(() => Iterator.from(0)).map { i => emitted.incrementAndGet(); i }
    val src = mode match
      case "fused"    => base
      case "async"    => base.async
      case "buffered" => base.buffer(1000, OverflowStrategy.backpressure).async
    await(src.take(1500).runForeach { _ =>
      Thread.sleep(1)
      consumed.incrementAndGet()
      peak.accumulateAndGet(emitted.get - consumed.get, math.max)
    })
    (peak.get, emitted.get)

  // Источник-очередь с буфером 100: offer не ждёт, при полном буфере новый элемент сбрасывается. Сколько из 5000 быстрых предложений принято.
  def queueDrops(): (Int, Int) =
    val (queue, done) = Source.queue[Int](100).toMat(Sink.foreach(_ => Thread.sleep(1)))(Keep.both).run()
    val results = (1 to 5000).map(i => queue.offer(i))
    queue.complete()
    await(done)
    (results.count(_ == QueueOfferResult.Enqueued), results.count(_ == QueueOfferResult.Dropped))

  // Тот же темп на акторе: отправитель не ждёт, почтовый ящик копит всё.
  def mailbox(): Long =
    val processed = AtomicLong()
    val slow: Behavior[Int] = Behaviors.receiveMessage { _ => Thread.sleep(1); processed.incrementAndGet(); Behaviors.same }
    val ref = system.systemActorOf(slow, "slow")
    (1 to 20000).foreach(ref ! _)
    20000 - processed.get

  // Исключение в стадии: по умолчанию поток падает; с resumingDecider сбойный элемент пропускается.
  def stageFailure(): (Int, String, Int) =
    val boom = (x: Int) => if x == 5 then throw IllegalStateException("bad element 5") else x
    val got = AtomicInteger()
    val default = Try(await(Source(1 to 10).map(boom).runForeach(_ => got.incrementAndGet())))
    val resumed = await(Source(1 to 10).map(boom).withAttributes(ActorAttributes.supervisionStrategy(Supervision.resumingDecider)).runWith(Sink.seq))
    (got.get, default.failed.map(_.getMessage).getOrElse("no failure"), resumed.size)

  // Источник, который падает после трёх элементов: перезапуск с паузой, не больше трёх перезапусков.
  // Исчерпав перезапуски, обёртка пропускает последнюю ошибку дальше.
  def restart(): (Int, Int, String) =
    val starts = AtomicInteger(); val got = AtomicInteger()
    val settings = RestartSettings(20.millis, 100.millis, 0.0).withMaxRestarts(3, 10.seconds)
    val src = RestartSource.withBackoff(settings) { () =>
      starts.incrementAndGet()
      Source(1 to 4).map(i => if i == 4 then throw IllegalStateException("source failed") else i)
    }
    val end = Try(await(src.runForeach(_ => got.incrementAndGet())))
    (got.get, starts.get, end.failed.map(_.getMessage).getOrElse("completed"))

  // Источник, который завершается штатно, после одного элемента: withBackoff перезапускает и его, onFailuresWithBackoff — только после ошибки.
  def restartOnCompletion(): (Int, Int) =
    val settings = RestartSettings(20.millis, 100.millis, 0.0).withMaxRestarts(2, 10.seconds)
    val any = await(RestartSource.withBackoff(settings)(() => Source.single(42)).runWith(Sink.seq)).size
    val onFailures = await(RestartSource.onFailuresWithBackoff(settings)(() => Source.single(42)).runWith(Sink.seq)).size
    (any, onFailures)

  // Счётчик-актор, который падает на «boom». Без надзора — останавливается; restart — состояние с нуля; resume — сохраняется.
  sealed trait Cmd
  final case class Add(n: Int) extends Cmd
  case object Boom extends Cmd
  final case class Get(replyTo: ActorRef[Int]) extends Cmd

  def counter(total: Int): Behavior[Cmd] = Behaviors.receiveMessage {
    case Add(n)       => counter(total + n)
    case Boom         => throw IllegalStateException("boom")
    case Get(replyTo) => replyTo ! total; Behaviors.same
  }

  // Наблюдатель ждёт сигнала Terminated: остановку актора проверяет он, а не таймаут ask.
  def watcher(target: ActorRef[?], stopped: Promise[Unit]): Behavior[Nothing] = Behaviors.setup[Nothing] { ctx =>
    ctx.watch(target)
    Behaviors.receiveSignal[Nothing] { case (_, Terminated(_)) => stopped.trySuccess(()); Behaviors.stopped }
  }

  def afterBoom(name: String, behavior: Behavior[Cmd]): (String, Boolean) =
    val ref = system.systemActorOf(behavior, name)
    val stopped = Promise[Unit]()
    system.systemActorOf(watcher(ref, stopped), name + "-watcher")
    ref ! Add(5); ref ! Add(7); ref ! Boom
    given Timeout = 300.millis
    val reply = Try(await(ref.ask[Int](Get(_)), 2.seconds)).fold(e => "no reply: " + e.getClass.getSimpleName, _.toString)
    (reply, Try(await(stopped.future, 2.seconds)).isSuccess)

  // ask к актору, который не отвечает: таймаут.
  def askTimeout(): String =
    val silent = system.systemActorOf(Behaviors.ignore[Get], "silent")
    given Timeout = 100.millis
    Try(await(silent.ask[Int](Get(_)), 2.seconds)).fold(_.getClass.getSimpleName, _.toString)

  // ask с таймаутом короче работы: отправитель получает таймаут, а актор всё равно выполняет команду.
  // Работа актора ждёт защёлку, которую проба открывает только после TimeoutException: «в момент таймаута работы нет»
  // не зависит от планировщика. Выполнение подтверждает отдельный сигнал из самого актора; его отсутствие роняет пробу.
  final case class Slow(replyTo: ActorRef[Int])

  def lateWork(): (String, Int, Int) =
    val release = CountDownLatch(1); val finished = Promise[Unit](); val done = AtomicInteger()
    val slow = system.systemActorOf(Behaviors.receiveMessage[Slow] { case Slow(r) =>
      release.await(); done.incrementAndGet(); finished.trySuccess(()); r ! 1; Behaviors.same }, "late")
    given Timeout = 100.millis
    // Сначала ждём завершения самого Future от ask: дедлайн теста (2 с) бросает исключение и роняет пробу,
    // а не сливается с таймаутом ask. Исход — по значению завершённого Future.
    // finally открывает защёлку и на аварийном пути: иначе актор висит в release.await() и ActorSystem не завершится.
    try
      val reply = Await.ready(slow.ask[Int](Slow(_)), 2.seconds).value.get.fold(_.getClass.getSimpleName, _.toString)
      val atTimeout = done.get
      release.countDown()
      await(finished.future, 2.seconds)   // без подтверждения из актора проба падает
      (reply, atTimeout, done.get)
    finally release.countDown()

  // mapAsync(4) держит четыре места и выдаёт результаты по порядку. Первый Future удержан, следующие три готовы сразу:
  // стартует ли пятый элемент, пока первый не готов? Окно наблюдения — 300 мс после старта четырёх.
  def mapAsyncOrder(): (Int, Int, String) =
    val started = AtomicInteger(); val first = Promise[Int]()
    val done = Source(1 to 5).mapAsync(4) { i => started.incrementAndGet(); if i == 1 then first.future else Future.successful(i) }.runWith(Sink.seq)
    val deadline = System.nanoTime() + 2.seconds.toNanos
    while started.get < 4 && System.nanoTime() < deadline do Thread.sleep(5)
    Thread.sleep(300)
    val whilePending = started.get
    first.success(1)
    val out = await(done)
    (whilePending, started.get, out.mkString(","))

  def main(args: Array[String]): Unit =
    try experiments()
    finally
      system.terminate()
      await(system.whenTerminated, 60.seconds)

  def experiments(): Unit =
    val (fusedPeak, _) = inFlight("fused")
    val (asyncPeak, asyncEmitted) = inFlight("async")
    val (bufPeak, _) = inFlight("buffered")
    val (enqueued, dropped) = queueDrops()
    val pending = mailbox()
    val (startedPending, startedTotal, order) = mapAsyncOrder()
    println(s"""{"probe":"backpressure","fused_peak_in_flight":$fusedPeak,"async_peak_in_flight":$asyncPeak,"async_emitted":$asyncEmitted,"buffered_peak_in_flight":$bufPeak,""" +
      s""""queue_enqueued":$enqueued,"queue_dropped":$dropped,"actor_pending_after_send":$pending,""" +
      s""""mapasync_started_while_first_pending":$startedPending,"mapasync_started_total":$startedTotal,"mapasync_output":"$order"}""")
    val (before, why, resumed) = stageFailure()
    val (restarted, starts, restartEnd) = restart()
    val (completedAny, completedOnFailures) = restartOnCompletion()
    println(s"""{"probe":"stream_failures","default_elements_before_failure":$before,"default_failure":"$why","resumed_elements":$resumed,""" +
      s""""restart_elements":$restarted,"restart_starts":$starts,"restart_end":"$restartEnd",""" +
      s""""completing_with_backoff_elements":$completedAny,"completing_on_failures_elements":$completedOnFailures}""")
    val (plain, plainStopped) = afterBoom("plain", counter(0))
    val (restarting, restartingStopped) = afterBoom("restarting", Behaviors.supervise(counter(0)).onFailure[IllegalStateException](SupervisorStrategy.restart))
    val (resuming, resumingStopped) = afterBoom("resuming", Behaviors.supervise(counter(0)).onFailure[IllegalStateException](SupervisorStrategy.resume))
    val (lateReply, lateAtTimeout, lateAfter) = lateWork()
    println(s"""{"probe":"actor_supervision","no_supervision":"$plain","no_supervision_terminated":$plainStopped,""" +
      s""""restart":"$restarting","restart_terminated":$restartingStopped,"resume":"$resuming","resume_terminated":$resumingStopped,""" +
      s""""ask_silent":"${askTimeout()}","late_reply":"$lateReply","late_done_at_timeout":$lateAtTimeout,"late_done_after":$lateAfter}""")
