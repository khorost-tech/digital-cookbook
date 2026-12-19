import io.getquill.*

final case class Orders(id: Long, customer: String, state: String)
val ctx = new SqlMirrorContext(PostgresDialect, SnakeCase)
import ctx.*

// Номер заказа сравнивается со строкой.
def byId(id: String) = ctx.run(query[Orders].filter(_.id == lift(id)))
