import io.getquill.*

final case class Orders(id: Long, customer: String, state: String)
val ctx = new SqlMirrorContext(PostgresDialect, SnakeCase)
import ctx.*

// Опечатка в имени поля.
def byCustomer(name: String) = ctx.run(query[Orders].filter(_.custmer == lift(name)))
