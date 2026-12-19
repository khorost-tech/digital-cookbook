import io.getquill.*

final case class Orders(id: Long, customer: String, state: String)
val ctx = new SqlMirrorContext(PostgresDialect, SnakeCase)
import ctx.*

// Поле модели верное, а отображение на столбец — с опечаткой: Quill проверяет модель, а не схему базы.
inline def orders = quote(querySchema[Orders]("orders", _.customer -> "custmer"))
def byId(id: Long) = ctx.run(orders.filter(_.id == lift(id)))
