import cats.effect.{IO, Ref}
import cats.syntax.all.*
import scala.concurrent.duration.*

// 40 тестов по 50 мс: какой фреймворк параллелит. И общий Ref: тест пишет своё значение, ждёт и читает.
// Реальное время набора: отметка начала и конца каждого теста в файл target/stamps/<набор>.txt (время из отчёта — сумма тестов).
object Stamp:
  def mark(suite: String): IO[Unit] = IO.blocking {
    val d = java.nio.file.Path.of("target/stamps"); java.nio.file.Files.createDirectories(d)
    java.nio.file.Files.writeString(d.resolve(suite + ".txt"), System.currentTimeMillis.toString + "\n",
      java.nio.file.StandardOpenOption.CREATE, java.nio.file.StandardOpenOption.APPEND)
  }.void

object Shared:
  val cell = new java.util.concurrent.atomic.AtomicInteger(0)
  def check(i: Int): IO[Boolean] = IO(cell.set(i)) >> IO.sleep(20.millis) >> IO(cell.get == i)

class MunitSpeed extends munit.CatsEffectSuite:
  (1 to 40).foreach(i => test(s"t$i")(Stamp.mark("munit") >> IO.sleep(50.millis) >> Stamp.mark("munit")))

object WeaverSpeed extends weaver.SimpleIOSuite:
  (1 to 40).foreach(i => test(s"t$i")(Stamp.mark("weaver") >> IO.sleep(50.millis) >> Stamp.mark("weaver").as(success)))

object ZioSpeed extends zio.test.ZIOSpecDefault:
  import zio.test.*
  def spec = suite("zs")((1 to 40).map(i => test(s"t$i")(zmark *> zio.ZIO.sleep(zio.Duration.fromMillis(50)) *> zmark.as(assertCompletes)) @@ TestAspect.withLiveClock)*)
  val zmark = zio.ZIO.attemptBlocking {
    val d = java.nio.file.Path.of("target/stamps"); java.nio.file.Files.createDirectories(d)
    java.nio.file.Files.writeString(d.resolve("zio.txt"), System.currentTimeMillis.toString + "\n",
      java.nio.file.StandardOpenOption.CREATE, java.nio.file.StandardOpenOption.APPEND)
  }.orDie

class MunitShared extends munit.CatsEffectSuite:
  (1 to 20).foreach(i => test(s"s$i")(Shared.check(i).map(assert(_))))

object WeaverShared extends weaver.SimpleIOSuite:
  val w = new java.util.concurrent.atomic.AtomicInteger(0)
  (1 to 20).foreach(i => test(s"s$i")(IO(w.set(i)) >> IO.sleep(20.millis) >> IO(w.get).map(v => expect(v == i))))

object WeaverSerial extends weaver.SimpleIOSuite:
  override def maxParallelism = 1
  val w = new java.util.concurrent.atomic.AtomicInteger(0)
  (1 to 20).foreach(i => test(s"s$i")(IO(w.set(i)) >> IO.sleep(20.millis) >> IO(w.get).map(v => expect(v == i))))
