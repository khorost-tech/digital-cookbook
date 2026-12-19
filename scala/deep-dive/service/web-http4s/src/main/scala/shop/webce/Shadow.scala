package shop.webce

import cats.effect.IO
import org.http4s.HttpRoutes
import org.http4s.dsl.io.*

// Затенение: широкий шаблон стоит первым, узкий недостижим — компилятор предупреждает, отвечает первый случай.
object Shadow:
  val routes: HttpRoutes[IO] = HttpRoutes.of[IO] {
    case GET -> Root / "dup" / _ => Ok("first")
    case GET -> Root / "dup" / LongVar(_) => Ok("second")
  }
