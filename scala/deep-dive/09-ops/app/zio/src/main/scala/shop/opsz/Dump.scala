package shop.opsz

import zio.*

// Дамп файберов ZIO изнутри программы: Fiber.dumpAll; трассировка всегда включена.
object Dump extends ZIOAppDefault:
  def waitingForever(i: Int): UIO[Unit] = ZIO.never.flatMap(_ => ZIO.succeed(i).unit)
  def stepOne: Task[Int] = ZIO.succeed(1).flatMap(n => stepTwo.map(_ + n))
  def stepTwo: Task[Int] = ZIO.sleep(1.milli).flatMap(_ => stepThree)
  def stepThree: Task[Int] = ZIO.fail(RuntimeException("boom"))

  def run =
    for
      _ <- ZIO.foreachDiscard(1 to 5)(i => waitingForever(i).forkDaemon)
      _ <- ZIO.sleep(50.millis)
      dump <- ZIO.collectAll(List(Fiber.roots)).map(_.head.size)
      cause <- stepOne.cause
      text = cause.prettyPrint
      user = List("stepOne", "stepTwo", "stepThree").filter(text.contains)
      _ <- Console.printLine(s"""{"probe":"dump_zio","root_fibers":$dump,"user_frames":[${user.map("\"" + _ + "\"").mkString(",")}]}""")
    yield ()
