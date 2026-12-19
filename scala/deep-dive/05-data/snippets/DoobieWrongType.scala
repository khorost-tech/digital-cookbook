import doobie.*
import doobie.implicits.*

// Столбец text читается как Long.
val wrongType: Query0[Long] = sql"select customer from orders where id = 1".query[Long]
