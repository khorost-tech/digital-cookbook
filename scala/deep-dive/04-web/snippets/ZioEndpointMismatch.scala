import zio.*
import zio.http.*
import zio.http.codec.PathCodec
import zio.http.endpoint.Endpoint
import zio.schema.{DeriveSchema, Schema}

final case class View(id: Long, customer: String)
given Schema[View] = DeriveSchema.gen

// Эндпоинт объявляет ответ View, а реализация возвращает строку.
val orders = Endpoint(RoutePattern.GET / "orders" / PathCodec.long("id")).out[View]
val route = orders.implement((id: Long) => ZIO.succeed(s"order $id"))
