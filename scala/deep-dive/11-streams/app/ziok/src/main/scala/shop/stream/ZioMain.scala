package shop.stream

import zio.*
import zio.kafka.consumer.*
import zio.kafka.consumer.Consumer.{AutoOffsetStrategy, OffsetRetrieval}
import zio.kafka.serde.Serde
import zio.stream.ZStream

// Потребитель на zio-kafka: те же режимы.
object ZioMain extends ZIOAppDefault:
  val settings = ConsumerSettings(List(Env.bootstrap)).withGroupId(Env.group).withOffsetRetrieval(OffsetRetrieval.Auto(AutoOffsetStrategy.Earliest))
    .withProperty("max.poll.interval.ms", Env.maxPollMs).withProperty("session.timeout.ms", Env.sessionMs).withProperty("interceptor.classes", "shop.stream.CommitTrace")

  def process(r: CommittableRecord[String, String]): Task[Offset] =
    ZIO.attemptBlocking { Journal.work(); Journal.write(r.partition, r.offset.offset, r.key, r.value) }.as(r.offset)

  val sub = Subscription.topics(Env.topic)
  def commits(s: ZStream[Any, Throwable, Offset]) = s.aggregateAsync(Consumer.offsetBatches).mapZIO(_.commit)

  def stream(c: Consumer): ZStream[Any, Throwable, Any] =
    val plain = c.plainStream(sub, Serde.string, Serde.string)
    Env.mode match
      case "before"      => plain.mapZIO(r => r.offset.commit *> process(r).unit)
      case "partitioned" => commits(c.partitionedStream(sub, Serde.string, Serde.string).flatMapPar(16)((_, p) => p.mapZIO(process)))
      case "unordered"   => commits(plain.mapZIOParUnordered(8)(process))
      case _             => commits(plain.mapZIO(process))

  val idle = ZIO.succeed(Journal.idle).repeat(Schedule.spaced(200.millis) *> Schedule.recurUntil[Boolean](identity)).unit

  def run = ZIO.scoped(Consumer.make(settings).flatMap(c => stream(c).runDrain race idle))
