import zio.*
import zio.http.*

// Номер заказа из пути — Long, а обработчик ждёт String.
val routes = Routes(Method.GET / "orders" / long("id") -> handler { (id: String, _: Request) => Response.text(id) })
