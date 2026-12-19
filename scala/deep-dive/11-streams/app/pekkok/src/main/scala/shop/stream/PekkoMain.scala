package shop.stream

import org.apache.pekko.actor.ActorSystem
import org.apache.pekko.kafka.{CommitterSettings, ConsumerSettings, Subscriptions}
import org.apache.pekko.kafka.scaladsl.{Committer, Consumer}
import org.apache.kafka.common.serialization.StringDeserializer
import org.apache.pekko.stream.scaladsl.Keep
import scala.concurrent.{Await, Future}
import scala.concurrent.duration.*

// Потребитель на Pekko Connectors Kafka. MODE: after — последовательно, фиксация после обработки; unordered — mapAsyncUnordered.
object PekkoMain:
  def main(a: Array[String]): Unit =
    given system: ActorSystem = ActorSystem("k")
    given scala.concurrent.ExecutionContext = system.dispatcher
    val settings = ConsumerSettings(system, StringDeserializer(), StringDeserializer()).withBootstrapServers(Env.bootstrap).withGroupId(Env.group)
      .withProperty("auto.offset.reset", "earliest").withProperty("enable.auto.commit", "false").withProperty("max.poll.interval.ms", Env.maxPollMs).withProperty("session.timeout.ms", Env.sessionMs).withProperty("interceptor.classes", "shop.stream.CommitTrace")
    def process(m: org.apache.pekko.kafka.ConsumerMessage.CommittableMessage[String, String]) = Future(blocking { Journal.work(); Journal.write(m.record.partition, m.record.offset, m.record.key, m.record.value) }).map(_ => m.committableOffset)
    val committer = CommitterSettings(system).withMaxBatch(50).withMaxInterval(200.millis)
    val src = Consumer.committableSource(settings, Subscriptions.topics(Env.topic))
    val flow = Env.mode match
      case "unordered" => src.mapAsyncUnordered(8)(process).toMat(Committer.sink(committer))(Keep.both)
      case _           => src.mapAsync(1)(process).toMat(Committer.sink(committer))(Keep.both)
    val (control, done) = flow.run()
    // Сбой потока не должен выглядеть как простой: печатаем причину и завершаемся.
    done.failed.foreach { e => println(s"""{"stream_failed":"$e"}"""); Runtime.getRuntime.halt(3) }
    while !Journal.idle do Thread.sleep(200)
    // Записи обработаны, смещения зафиксированы за время простоя; остановка источника — с ограничением времени, затем выход.
    scala.util.Try(Await.ready(control.shutdown(), 5.seconds))
    Runtime.getRuntime.halt(0)

  private inline def blocking[T](inline f: => T): T = scala.concurrent.blocking(f)
