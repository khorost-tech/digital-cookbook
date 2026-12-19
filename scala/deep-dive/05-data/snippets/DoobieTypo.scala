import doobie.*
import doobie.implicits.*

// Опечатка в имени столбца: SQL — строка, компилятор её не разбирает.
val typo: Query0[String] = sql"select custmer from orders where id = 1".query[String]
