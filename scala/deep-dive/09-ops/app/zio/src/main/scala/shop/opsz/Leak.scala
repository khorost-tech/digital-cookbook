package shop.opsz

import zio.*

// То же на ZIO: .fork привязан к родителю и прерывается с ним; .forkDaemon живёт в глобальной области.
object Leak extends ZIOAppDefault:
  def ticker(n: Ref[Long]): UIO[Nothing] = (n.update(_ + 1) *> ZIO.sleep(5.millis)).forever

  def afterParent(parent: Ref[Long] => UIO[Any]): UIO[(Long, Long)] =
    for
      n <- Ref.make(0L)
      f <- parent(n).fork
      _ <- ZIO.sleep(100.millis)
      _ <- f.interrupt
      a <- n.get
      _ <- ZIO.sleep(300.millis)
      b <- n.get
    yield (a, b)

  def run =
    for
      fork   <- afterParent(n => ticker(n).fork *> ZIO.never)
      daemon <- afterParent(n => ticker(n).forkDaemon *> ZIO.never)
      _ <- Console.printLine(s"""{"probe":"leak_zio","fork":{"at_cancel":${fork._1},"later":${fork._2}},"fork_daemon":{"at_cancel":${daemon._1},"later":${daemon._2}}}""")
    yield ()
