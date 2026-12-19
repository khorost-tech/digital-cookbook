import zio.*
import zio.http.*
import zio.http.codec.PathCodec
import zio.http.endpoint.Endpoint
import zio.http.endpoint.openapi.{OpenAPIGen, OpenAPI}
import zio.schema.{DeriveSchema, Schema}

final case class View(id: Long, customer: String)
given Schema[View] = DeriveSchema.gen

// Контроль: реализация возвращает объявленный View; из того же описания строится OpenAPI.
val orders = Endpoint(RoutePattern.GET / "orders" / PathCodec.long("id")).out[View]
val route = orders.implement((id: Long) => ZIO.succeed(View(id, "alice")))
val spec: OpenAPI = OpenAPIGen.fromEndpoints(orders)
