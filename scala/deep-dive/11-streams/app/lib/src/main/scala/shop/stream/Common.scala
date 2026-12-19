package shop.stream

import java.nio.file.{Files, Path, StandardOpenOption}
import java.util.concurrent.atomic.AtomicLong

// Общий контракт зондов: каждая обработанная запись — строка «partition:offset:key:seq» в файл журнала;
// CRASH_AFTER — аварийный останов (Runtime.halt) после N записей; IDLE_MS — выход, когда записей нет столько времени.
object Env:
  def get(k: String, d: String): String = sys.env.getOrElse(k, d)
  val bootstrap = get("BOOTSTRAP", "scala-streams-kafka:9092")
  val topic = get("TOPIC", "orders")
  val group = get("GROUP", "g")
  val sink = Path.of(get("SINK", "/tmp/sink.log"))
  val crashAfter = get("CRASH_AFTER", "0").toLong
  val sleepMs = get("SLEEP_MS", "0").toLong
  val jitterMs = get("JITTER_MS", "0").toInt
  val idleMs = get("IDLE_MS", "4000").toLong
  val runMs = get("RUN_MS", "60000").toLong
  val sessionMs = get("SESSION_MS", "6000")
  val maxPollMs = get("MAX_POLL_MS", "300000")
  val mode = get("MODE", "after")
  val crashBefore = get("CRASH_BEFORE", "0") == "1"
  val stall = get("STALL", "")                 // «партиция:смещение»: эта запись зависает, остальные идут дальше
  val trace = get("TRACE", "0") == "1"         // пятое поле журнала — время записи, мс
  val commits = get("COMMITS", "")             // файл подтверждённых брокером фиксаций: «мс:партиция:смещение»

object Journal:
  private val count = AtomicLong(0)
  @volatile var lastAt: Long = 0L
  private val startedAt = System.nanoTime
  private val rnd = new java.util.Random()
  def work(): Unit =
    val d = Env.sleepMs + (if Env.jitterMs > 0 then rnd.nextInt(Env.jitterMs).toLong else 0L)
    if d > 0 then Thread.sleep(d)
  def write(partition: Int, offset: Long, key: String, value: String): Unit =
    if s"$partition:$offset" == Env.stall then Thread.sleep(3600000L)   // вне блокировки журнала: остальные записи не ждут
    append(partition, offset, key, value)
  private def append(partition: Int, offset: Long, key: String, value: String): Unit = synchronized {
    // CRASH_BEFORE=1: сбой между фиксацией смещения и записью результата — окно потери при фиксации до обработки.
    if Env.crashBefore && Env.crashAfter > 0 && count.get + 1 >= Env.crashAfter then Runtime.getRuntime.halt(137)
    val at = if Env.trace then s":${System.currentTimeMillis}" else ""
    Files.writeString(Env.sink, s"$partition:$offset:$key:$value$at\n", StandardOpenOption.CREATE, StandardOpenOption.APPEND)
    lastAt = System.nanoTime
    if Env.crashAfter > 0 && count.incrementAndGet() >= Env.crashAfter then Runtime.getRuntime.halt(137)
  }
  // Выход: записи были и прекратились, либо вышел общий срок запуска.
  def idle: Boolean = (lastAt != 0L && (System.nanoTime - lastAt) / 1000000 > Env.idleMs) || (System.nanoTime - startedAt) / 1000000 > Env.runMs
