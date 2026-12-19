package shop.pekko

import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.{CountDownLatch, Executors}
import org.apache.pekko.actor.typed.scaladsl.AskPattern.*
import org.apache.pekko.actor.typed.scaladsl.Behaviors
import org.apache.pekko.actor.typed.{ActorRef, ActorSystem, Behavior}
import org.apache.pekko.util.Timeout
import scala.concurrent.Await
import scala.concurrent.duration.*

// Изолированное состояние: Threads потоков по Increments прибавлений к одному счётчику.
// Общее поле без синхронизации, AtomicLong (контроль) и актор, который владеет числом и обрабатывает сообщения по одному.
object State:
  val Threads = 8; val Increments = 200_000

  final class Box { var n = 0L }

  sealed trait Msg
  case object Inc extends Msg
  final case class Read(replyTo: ActorRef[Long]) extends Msg

  def counter(n: Long): Behavior[Msg] = Behaviors.receiveMessage {
    case Inc            => counter(n + 1)
    case Read(replyTo)  => replyTo ! n; Behaviors.same
  }

  def hammer(body: () => Unit): Unit =
    val pool = Executors.newFixedThreadPool(Threads)
    val start = CountDownLatch(1); val done = CountDownLatch(Threads)
    (1 to Threads).foreach(_ => pool.execute { () => start.await(); var i = 0; while i < Increments do { body(); i += 1 }; done.countDown() })
    start.countDown(); done.await(); pool.shutdown()

  def main(args: Array[String]): Unit =
    val box = Box(); hammer(() => box.n += 1)
    val atomic = AtomicLong(); hammer(() => atomic.incrementAndGet())
    given system: ActorSystem[Msg] = ActorSystem(counter(0), "state")
    hammer(() => system ! Inc)
    given Timeout = 30.seconds
    val actor = Await.result(system.ask(Read(_)), 30.seconds)
    println(s"""{"probe":"state","expected":${Threads.toLong * Increments},"shared_var":${box.n},"atomic":${atomic.get},"actor":$actor}""")
    system.terminate()
    Await.result(system.whenTerminated, 30.seconds)
