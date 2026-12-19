import io.getquill.*

final case class Orders(id: Long, customer: String, state: String)
val ctx = new SqlMirrorContext(PostgresDialect, SnakeCase)
import ctx.*

// Контроль: поля и типы верны.
def byId(id: Long) = ctx.run(query[Orders].filter(_.id == lift(id)))
