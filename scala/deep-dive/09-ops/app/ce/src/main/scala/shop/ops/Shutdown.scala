package shop.ops

import cats.effect.{IO, IOApp, Resource}
import com.comcast.ip4s.{Port, ipv4}
import org.http4s.HttpRoutes
import org.http4s.dsl.io.*
import org.http4s.ember.server.EmberServerBuilder
import org.typelevel.log4cats.LoggerFactory
import org.typelevel.log4cats.noop.NoOpFactory
import scala.concurrent.duration.*

// Завершение по SIGTERM: пул открыт раньше сервера, сервер — раньше прочего; медленный запрос в полёте.
// DRAIN_MS — shutdownTimeout сервера; каждое событие жизненного цикла — строка JSON в stdout.
object Shutdown extends IOApp.Simple:
  given LoggerFactory[IO] = NoOpFactory[IO]

  def event(name: String, id: Option[String] = None): IO[Unit] =
    IO.realTime.flatMap(t => IO.println(s"""{"event":"$name","id":"${id.getOrElse("")}","at_ms":${t.toMillis}}"""))
  def named(name: String): Resource[IO, Unit] = Resource.make(event(name + "_open"))(_ => event(name + "_close"))

  object Ms extends QueryParamDecoderMatcher[Int]("ms")
  object Id extends OptionalQueryParamDecoderMatcher[String]("id")
  val routes = HttpRoutes.of[IO] {
    case GET -> Root / "slow" :? Ms(ms) +& Id(id) =>
      (event("handler_start", id) >> IO.sleep(ms.millis) >> event("handler_end", id) >> Ok("done"))
        .onCancel(event("handler_cancelled", id))
  }
  // Предел времени на обработчик: middleware отвечает 503 и отменяет обработчик.
  val limited = org.http4s.server.middleware.Timeout(200.millis)(routes.orNotFound)

  val run: IO[Unit] =
    val drain = sys.env.getOrElse("DRAIN_MS", "10000").toInt.millis
    val port = Port.fromString(sys.env.getOrElse("PORT", "8080")).get
    val app = for
      _ <- named("pool")
      _ <- EmberServerBuilder.default[IO].withHost(ipv4"0.0.0.0").withPort(port).withHttpApp(if sys.env.contains("LIMIT") then limited else routes.orNotFound)
             .withShutdownTimeout(drain).build.onFinalize(event("server_closed"))
      _ <- named("after_server")
      _ <- Resource.eval(event("ready"))
    yield ()
    app.useForever
