import io.getquill.*

final case class Orders(id: Long, customer: String, state: String)
val ctx = new SqlMirrorContext(PostgresDialect, SnakeCase)
import ctx.*

// Запрос собирается из значения, известного только при выполнении: SQL уже не строится при компиляции.
def byState(onlyCreated: Boolean) =
  val base = quote(query[Orders])
  val q = if onlyCreated then quote(base.filter(_.state == "Created")) else base
  ctx.run(q)
