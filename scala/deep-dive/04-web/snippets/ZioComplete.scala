import zio.*
import zio.http.*

// Контроль: тип параметра и обработчик согласованы.
val routes = Routes(Method.GET / "orders" / long("id") -> handler { (id: Long, _: Request) => Response.text((id + 1).toString) })
