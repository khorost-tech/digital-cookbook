package shop.opsz

import zio.*

// То же на ZIO: срок завершения — ZIOApp.gracefulShutdownTimeout (переменная GRACE_MS).
object HangFinal extends ZIOAppDefault:
  override def gracefulShutdownTimeout: Duration = sys.env.get("GRACE_MS").map(_.toInt.millis).getOrElse(super.gracefulShutdownTimeout)

  def run = ZIO.scoped {
    ZIO.acquireRelease(Console.printLine("""{"event":"ready"}""").orDie)(_ => Console.printLine("""{"event":"finalizer_start"}""").orDie *> ZIO.never) *> ZIO.never
  }
