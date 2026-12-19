import cats.effect.IO
import zio.ZIO

// Одна и та же именованная ошибка в эффекте на пяти фреймворках. Контроль в каждом наборе показывает, что фреймворк видит провал,
// а отдельный тест в Weaver и zio-test — что отрицательная проверка внутри успешного эффекта тоже считается провалом.
final class PlantedFailure extends RuntimeException("planted-failure")

class ScalaTestForgotten extends org.scalatest.funsuite.AnyFunSuite:
  test("effect-fails") { IO.raiseError[Unit](PlantedFailure()) }
  test("zio-fails") { ZIO.fail(PlantedFailure()) }
  test("control-fails") { throw PlantedFailure() }

class MUnitForgotten extends munit.FunSuite:
  test("effect-fails") { IO.raiseError[Unit](PlantedFailure()) }
  test("control-fails") { throw PlantedFailure() }

class MUnitCeForgotten extends munit.CatsEffectSuite:
  test("effect-fails") { IO.raiseError[Unit](PlantedFailure()) }
  test("control-passes") { IO(assertEquals(1, 1)) }

object WeaverForgotten extends weaver.SimpleIOSuite:
  pureTest("control-passes") { expect(1 == 1) }
  test("effect-fails") { IO.raiseError[weaver.Expectations](PlantedFailure()) }
  test("check-fails") { IO(expect(1 == 2)) }

object ZioForgotten extends zio.test.ZIOSpecDefault:
  import zio.test.*
  def spec = suite("zio")(
    test("effect-fails") { ZIO.fail(PlantedFailure()).as(assertCompletes) },
    test("check-fails") { ZIO.succeed(assertTrue(1 == 2)) },
    test("control-passes") { assertTrue(1 == 1) },
  )
