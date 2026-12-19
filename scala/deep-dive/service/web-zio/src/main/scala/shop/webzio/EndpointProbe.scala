package shop.webzio

import zio.*
import zio.http.*
import zio.http.codec.PathCodec
import zio.http.endpoint.Endpoint
import zio.http.endpoint.openapi.OpenAPIGen
import zio.schema.{DeriveSchema, Schema}

// Endpoint как описание контракта: путь, успешный ответ View и объявленная ошибка 404. Реализация — отдельно.
// Проба вызывает маршруты в процессе и печатает статусы и коды ответов, которые попали в OpenAPI.
object EndpointProbe extends ZIOAppDefault:
  final case class View(id: Long, customer: String)
  final case class NotFound(error: String)
  given Schema[View] = DeriveSchema.gen
  given Schema[NotFound] = DeriveSchema.gen

  val orders = Endpoint(RoutePattern.GET / "orders" / PathCodec.long("id")).out[View].outError[NotFound](Status.NotFound)

  val routes: Routes[Any, Nothing] = Routes(orders.implement { (id: Long) =>
    if id == 1 then ZIO.succeed(View(id, "alice")) else ZIO.fail(NotFound("order not found"))
  })

  def call(path: String): UIO[String] = ZIO.scoped {
    for
      url  <- ZIO.succeed(URL.decode(path).toOption.get)
      resp <- routes.runZIO(Request.get(url))
      body <- resp.body.asString.orDie
    yield s"""{"status":${resp.status.code},"body":${body.toJson}}"""
  }

  extension (s: String) def toJson: String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

  def run =
    for
      found   <- call("/orders/1")
      missing <- call("/orders/42")
      spec     = OpenAPIGen.fromEndpoints(orders).toJson
      _       <- Console.printLine(s"""{"found":$found,"missing":$missing,"openapi":${spec.toJson}}""")
    yield ()
