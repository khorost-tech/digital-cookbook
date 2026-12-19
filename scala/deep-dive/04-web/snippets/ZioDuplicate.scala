import zio.*
import zio.http.*

// Два обработчика на один и тот же путь и метод.
val routes = Routes(
  Method.GET / "orders" / long("id") -> handler { (id: Long, _: Request) => Response.text("first") },
  Method.GET / "orders" / long("id") -> handler { (id: Long, _: Request) => Response.text("second") })
