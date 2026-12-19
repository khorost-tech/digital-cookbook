package shop.zio

import zio.*
import zio.http.*
import shop.{Orders, Sample}

object Main extends ZIOAppDefault:
  val routes: Routes[Any, Response] =
    Routes(Method.GET / "orders" / "1" -> handler((_: Request) => Response.json(Orders.toJson(Sample.walk()))))

  def run: ZIO[Any, Throwable, Nothing] =
    Server.serve(routes).provide(Server.defaultWithPort(sys.env.getOrElse("PORT", "8080").toInt))
