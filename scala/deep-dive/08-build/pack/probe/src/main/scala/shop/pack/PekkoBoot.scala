package shop.pack

import org.apache.pekko.actor.typed.scaladsl.AskPattern.*
import org.apache.pekko.actor.typed.scaladsl.Behaviors
import org.apache.pekko.actor.typed.{ActorRef, ActorSystem, Behavior}
import org.apache.pekko.util.Timeout
import scala.concurrent.duration.*
import scala.concurrent.{Await, Future}

// Pekko: система акторов, актор-счётчик и ask. Любая ошибка — строка JSON с ok=false, исходной причиной
// и её сообщением, код выхода 1; дедлайн ответа — 20 с.
object PekkoBoot:
  final case class Add(n: Int, replyTo: ActorRef[Int])

  def counter(total: Int): Behavior[Add] = Behaviors.receiveMessage { case Add(n, replyTo) =>
    replyTo ! (total + n); counter(total + n)
  }

  def rootOf(e: Throwable): Throwable = Iterator.iterate(e)(_.getCause).takeWhile(_ != null).toList.last
  def text(e: Throwable): String = Option(e.getMessage).getOrElse("").take(400).replaceAll("[\"\\\\]", "'")

  def main(args: Array[String]): Unit =
    // Диагностика: инициализация Props$ в основном потоке. Внутри ActorSystem та же ошибка случается в чужом потоке,
    // и наружу выходит только NoClassDefFoundError «Could not initialize class» без первопричины.
    val propsInit = try { org.apache.pekko.actor.Props.empty; "ok" } catch case e: Throwable =>
      s"${rootOf(e).getClass.getName}: ${text(rootOf(e))}"
    // Ловится и фатальное: в native image без метаданных Pekko падает ExceptionInInitializerError — его Try не ловит.
    val outcome: Either[Throwable, Long] = try Right {
      given system: ActorSystem[Add] = ActorSystem(counter(0), "boot")
      try
        given Timeout = 5.seconds
        val work: Future[Int] = system.ask[Int](Add(42, _))
        Await.result(work, 20.seconds).toLong
      finally
        system.terminate(); Await.ready(system.whenTerminated, 20.seconds)
    } catch case e: Throwable => Left(e)
    outcome match
      case Right(v) => println(s"""{"probe":"pekko","ok":true,"result":$v,"props_init":"$propsInit"}""")
      case Left(e) =>
        val root = rootOf(e)
        println(s"""{"probe":"pekko","ok":false,"error":"${e.getClass.getName}","root":"${root.getClass.getName}","root_message":"${text(root)}","props_init":"$propsInit"}""")
        sys.exit(1)
