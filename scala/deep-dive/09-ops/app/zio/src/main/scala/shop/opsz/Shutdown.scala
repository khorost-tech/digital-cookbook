package shop.opsz

import zio.*
import zio.http.*

// То же на ZIO-HTTP: пул — слой-область, сервер с gracefulShutdownTimeout, медленный запрос в полёте.
object Shutdown extends ZIOAppDefault:
  def event(name: String, id: String = ""): UIO[Unit] =
    Clock.currentTime(java.util.concurrent.TimeUnit.MILLISECONDS).flatMap(t => Console.printLine(s"""{"event":"$name","id":"$id","at_ms":$t}""").orDie)
  def named(name: String): URIO[Scope, Unit] = ZIO.acquireRelease(event(name + "_open"))(_ => event(name + "_close"))

  val routes = Routes(
    Method.GET / "slow" -> handler { (req: Request) =>
      val ms = req.url.queryParams.getAll("ms").headOption.flatMap(_.toIntOption).getOrElse(0)
      val id = req.url.queryParams.getAll("id").headOption.getOrElse("")
      val work = (event("handler_start", id) *> ZIO.sleep(ms.millis) *> event("handler_end", id)).onInterrupt(event("handler_cancelled", id)).as(Response.text("done"))
      // Предел времени на обработчик: 503 и прерывание обработчика.
      if sys.env.contains("LIMIT") then work.timeoutTo(Response.status(Status.ServiceUnavailable))(identity)(200.millis) else work
    })

  def run =
    val drain = sys.env.getOrElse("DRAIN_MS", "10000").toInt.millis
    val port = sys.env.getOrElse("PORT", "8080").toInt
    val cfg = Server.Config.default.port(port).gracefulShutdownTimeout(drain)
    (for
      _ <- named("pool")
      _ <- Server.install(routes)
      _ <- named("after_server")
      _ <- event("ready")
      _ <- ZIO.never
    yield ()).provideSome[Scope](
      // Конфигурация строится раньше сервера, поэтому её финализатор выполняется после закрытия слоя сервера: отметка server_closed.
      ZLayer.scoped(ZIO.acquireRelease(ZIO.succeed(cfg))(_ => event("server_closed"))),
      Server.live)
