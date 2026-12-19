package shop.ce

import cats.effect.{IO, IOApp}
import com.comcast.ip4s.{Port, ipv4, port}
import org.http4s.{HttpRoutes, MediaType}
import org.http4s.dsl.io.*
import org.http4s.ember.server.EmberServerBuilder
import org.http4s.headers.`Content-Type`
import org.typelevel.log4cats.LoggerFactory
import org.typelevel.log4cats.noop.NoOpFactory
import shop.{Orders, Sample}

object Main extends IOApp.Simple:
  given LoggerFactory[IO] = NoOpFactory[IO]

  val routes: HttpRoutes[IO] = HttpRoutes.of[IO] { case GET -> Root / "orders" / "1" =>
    Ok(Orders.toJson(Sample.walk()), `Content-Type`(MediaType.application.json))
  }

  def run: IO[Unit] =
    val p = sys.env.get("PORT").flatMap(Port.fromString).getOrElse(port"8080")
    EmberServerBuilder.default[IO].withHost(ipv4"0.0.0.0").withPort(p).withHttpApp(routes.orNotFound)
      .build.useForever
