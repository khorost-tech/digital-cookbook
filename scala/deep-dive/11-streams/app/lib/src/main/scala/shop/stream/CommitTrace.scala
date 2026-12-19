package shop.stream

import java.nio.file.{Files, Path, StandardOpenOption}
import java.util.Map as JMap
import org.apache.kafka.clients.consumer.{ConsumerInterceptor, ConsumerRecords, OffsetAndMetadata}
import org.apache.kafka.common.TopicPartition
import scala.jdk.CollectionConverters.*

// Перехватчик клиента Kafka: одна точка наблюдения для всех библиотек. onCommit вызывается, когда брокер подтвердил фиксацию.
class CommitTrace extends ConsumerInterceptor[Object, Object]:
  def onConsume(r: ConsumerRecords[Object, Object]): ConsumerRecords[Object, Object] = r
  def onCommit(m: JMap[TopicPartition, OffsetAndMetadata]): Unit = if Env.commits.nonEmpty then synchronized {
    val now = System.currentTimeMillis
    val lines = m.asScala.map((tp, o) => s"$now:${tp.partition}:${o.offset}\n").mkString
    Files.writeString(Path.of(Env.commits), lines, StandardOpenOption.CREATE, StandardOpenOption.APPEND)
  }
  def close(): Unit = ()
  def configure(c: JMap[String, ?]): Unit = ()
