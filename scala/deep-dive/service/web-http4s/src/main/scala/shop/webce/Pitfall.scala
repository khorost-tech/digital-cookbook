package shop.webce

import cats.effect.IO
import org.http4s.HttpRoutes
import org.http4s.circe.CirceEntityCodec.*
import org.http4s.dsl.io.*

// Ловушка: с CirceEntityCodec.* в области видимости строка кодируется как JSON-строка, а не как текст.
object Pitfall:
  val routes: HttpRoutes[IO] = HttpRoutes.of[IO] {
    case GET -> Root / "pitfall" / "text" => Ok("hello")
  }
