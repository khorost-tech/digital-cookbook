import cats.effect.IO
import org.http4s.HttpRoutes
import org.http4s.dsl.io.*

// Номер заказа из пути — Long, а обработчик обращается с ним как со строкой.
val routes = HttpRoutes.of[IO] { case GET -> Root / "orders" / LongVar(id) => Ok(id.length.toString) }
