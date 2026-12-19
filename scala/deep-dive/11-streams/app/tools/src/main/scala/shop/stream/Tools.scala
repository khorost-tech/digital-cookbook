package shop.stream

import org.apache.kafka.clients.consumer.{ConsumerConfig, ConsumerRecords, KafkaConsumer as Raw}
import org.apache.kafka.clients.producer.{KafkaProducer, ProducerRecord}
import org.apache.kafka.common.serialization.{StringDeserializer, StringSerializer}
import scala.jdk.CollectionConverters.*

// Заполнение темы: KEYS ключей по SEQ событий на ключ, порядок внутри ключа задан значением seq.
object Seed:
  def main(a: Array[String]): Unit =
    val keys = Env.get("KEYS", "100").toInt; val seqs = Env.get("SEQS", "10").toInt
    val p = KafkaProducer[String, String](Map[String, Object]("bootstrap.servers" -> Env.bootstrap, "acks" -> "all").asJava, StringSerializer(), StringSerializer())
    for s <- 0 until seqs; k <- 0 until keys do p.send(ProducerRecord(Env.topic, "k" + k, s.toString))
    p.flush(); p.close()
    println(s"""{"seeded":${keys * seqs}}""")

// Контроль: обычный цикл poll с обработкой внутри — медленная обработка выбивает из группы.
object RawLoop:
  def main(a: Array[String]): Unit =
    val props = Map[String, Object]("bootstrap.servers" -> Env.bootstrap, "group.id" -> Env.group, "enable.auto.commit" -> "false", "auto.offset.reset" -> "earliest",
      ConsumerConfig.MAX_POLL_INTERVAL_MS_CONFIG -> Env.maxPollMs, ConsumerConfig.MAX_POLL_RECORDS_CONFIG -> Env.get("MAX_POLL_RECORDS", "500"), ConsumerConfig.SESSION_TIMEOUT_MS_CONFIG -> Env.sessionMs)
    val c = Raw[String, String](props.asJava, StringDeserializer(), StringDeserializer())
    c.subscribe(java.util.List.of(Env.topic))
    var failed = ""; val t0 = System.nanoTime; val limit = Env.get("RUN_MS", "20000").toLong
    while failed.isEmpty && (System.nanoTime - t0) / 1000000 < limit do
      val rs: ConsumerRecords[String, String] = c.poll(java.time.Duration.ofMillis(500))
      rs.asScala.foreach { r => Journal.work(); Journal.write(r.partition, r.offset, r.key, r.value) }
      try if !rs.isEmpty then c.commitSync() catch case e: org.apache.kafka.clients.consumer.CommitFailedException => failed = e.getClass.getSimpleName
    c.close(java.time.Duration.ofSeconds(1))
    println(s"""{"raw":true,"commit_error":"$failed"}""")

// Значения — время события, по одному сообщению на аргумент EVENTS через запятую.
object Events:
  def main(a: Array[String]): Unit =
    val p = KafkaProducer[String, String](Map[String, Object]("bootstrap.servers" -> Env.bootstrap, "acks" -> "all").asJava, StringSerializer(), StringSerializer())
    Env.get("EVENTS", "").split(",").foreach(v => p.send(ProducerRecord(Env.topic, 0, "k", v)))
    p.flush(); p.close()
