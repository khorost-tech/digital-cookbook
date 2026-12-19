package shop.stream

import cats.effect.{IO, IOApp}
import fs2.kafka.*
import scala.concurrent.duration.*

// Потребитель на fs2-kafka. MODE: after — фиксация после обработки; before — до неё; partitioned — параллельно по партициям; unordered — parEvalMapUnordered.
object Fs2Main extends IOApp.Simple:
  val settings = ConsumerSettings[IO, String, String].withBootstrapServers(Env.bootstrap).withGroupId(Env.group).withEnableAutoCommit(false)
    .withAutoOffsetReset(AutoOffsetReset.Earliest).withProperty("max.poll.interval.ms", Env.maxPollMs).withProperty("session.timeout.ms", Env.sessionMs).withProperty("interceptor.classes", "shop.stream.CommitTrace")

  def process(r: ConsumerRecord[String, String]): IO[Unit] =
    IO.blocking { Journal.work(); Journal.write(r.partition, r.offset, r.key, r.value) }

  def consume: fs2.Stream[IO, Unit] = KafkaConsumer.stream(settings).subscribeTo(Env.topic).flatMap { c =>
    Env.mode match
      case "unordered"   => c.records.parEvalMapUnordered(8)(m => process(m.record).as(m.offset)).through(commitBatchWithin(50, 200.millis))
      case "before"      => c.records.evalTap(_.offset.commit).evalMap(m => process(m.record))
      case "partitioned" => c.partitionedRecords.map(_.evalMap(m => process(m.record).as(m.offset))).parJoinUnbounded.through(commitBatchWithin(50, 200.millis))
      case _             => c.records.evalMap(m => process(m.record).as(m.offset)).through(commitBatchWithin(50, 200.millis))
  }

  val run: IO[Unit] = consume.interruptWhen(fs2.Stream.awakeEvery[IO](200.millis).map(_ => Journal.idle)).compile.drain
