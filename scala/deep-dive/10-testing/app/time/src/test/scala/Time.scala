import cats.effect.{IO, Ref}
import cats.effect.testkit.TestControl
import scala.concurrent.duration.*

// Виртуальное время. CE: TestControl прогоняет часы; ZIO: TestClock надо двигать явно.
class CeTime extends munit.CatsEffectSuite:
  override def munitIOTimeout = 10.seconds
  val day: IO[FiniteDuration] = IO.monotonic.flatMap(a => (IO.sleep(1.hour) >> IO.unit).replicateA_(24) >> IO.monotonic.map(_ - a))

  test("embed-24h-virtual") { TestControl.executeEmbed(day).map(d => assertEquals(d, 24.hours)) }
  test("timeout-fires-at-virtual-deadline") {
    TestControl.executeEmbed(IO.sleep(2.hours).as("done").timeoutTo(1.hour, IO.pure("timed")).product(IO.monotonic))
      .map { case (r, at) => assertEquals(r, "timed"); assertEquals(at, 1.hour) }
  }
  test("non-termination-detected") {
    TestControl.executeEmbed(IO.never[Unit]).attempt.map(r => assert(r.left.exists(_.isInstanceOf[TestControl.NonTerminationException]), r.toString))
  }
  test("without-control-times-out-red") { IO.sleep(1.hour) }

object ZioTime extends zio.test.ZIOSpecDefault:
  import zio.*
  import zio.test.*
  def spec = suite("zio-time")(
    test("adjust-24h") {
      for
        f <- ZIO.sleep(24.hours).as(1).fork
        _ <- TestClock.adjust(24.hours)
        r <- f.join
      yield assertTrue(r == 1)
    },
    test("no-adjust-times-out-red") { ZIO.sleep(1.hour).as(assertCompletes) } @@ TestAspect.timeout(3.seconds),
  )
