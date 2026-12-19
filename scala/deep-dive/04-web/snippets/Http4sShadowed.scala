import cats.effect.IO
import org.http4s.HttpRoutes
import org.http4s.dsl.io.*

// Второй маршрут недостижим: первый шаблон шире и стоит раньше.
val routes = HttpRoutes.of[IO] {
  case GET -> Root / "orders" / _          => Ok("any")
  case GET -> Root / "orders" / LongVar(id) => Ok(id.toString)
}
