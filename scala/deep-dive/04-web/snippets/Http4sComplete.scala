import cats.effect.IO
import org.http4s.HttpRoutes
import org.http4s.dsl.io.*

// Контроль: тип параметра и обработчик согласованы.
val routes = HttpRoutes.of[IO] { case GET -> Root / "orders" / LongVar(id) => Ok((id + 1).toString) }
