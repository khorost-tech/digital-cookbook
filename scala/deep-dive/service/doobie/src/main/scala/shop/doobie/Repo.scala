package shop.doobie

import cats.syntax.all.*
import doobie.*
import doobie.implicits.*
import shop.{Line, Order, OrderState}

// Слой данных на Doobie: SQL — строка, результат читается в типы через Read; запрос — значение ConnectionIO.
object Repo:
  def lines(orderId: Long): ConnectionIO[List[Line]] =
    sql"select sku, qty, price_cents from order_lines where order_id = $orderId order by sku".query[Line].to[List]

  def findOrder(id: Long): ConnectionIO[Option[Order]] =
    for
      head  <- sql"select id, customer, state from orders where id = $id".query[(Long, String, String)].option
      items <- lines(id)
    yield head.map((i, c, s) => Order(i, c, items, OrderState.valueOf(s)))

  // N+1: список заказов одним запросом, строки — отдельным запросом на каждый заказ.
  def ordersNPlusOne(limit: Int): ConnectionIO[List[Order]] =
    sql"select id, customer, state from orders order by id limit $limit".query[(Long, String, String)].to[List]
      .flatMap(_.traverse((i, c, s) => lines(i).map(items => Order(i, c, items, OrderState.valueOf(s)))))

  // Одним запросом: LEFT JOIN — заказ без строк остаётся с пустым списком; группировка в памяти.
  def ordersJoined(limit: Int): ConnectionIO[List[Order]] =
    sql"""select o.id, o.customer, o.state, l.sku, l.qty, l.price_cents
          from (select * from orders order by id limit $limit) o left join order_lines l on l.order_id = o.id
          order by o.id, l.sku""".query[(Long, String, String, Option[Line])].to[List]
      .map(_.groupBy(_._1).toList.sortBy(_._1).map((i, rows) => Order(i, rows.head._2, rows.flatMap(_._4), OrderState.valueOf(rows.head._3))))

  // Контрпример: INNER JOIN теряет заказ без строк уже после выбора страницы.
  def ordersInnerJoined(limit: Int): ConnectionIO[List[Order]] =
    sql"""select o.id, o.customer, o.state, l.sku, l.qty, l.price_cents
          from (select * from orders order by id limit $limit) o join order_lines l on l.order_id = o.id
          order by o.id, l.sku""".query[(Long, String, String, Line)].to[List]
      .map(_.groupBy(_._1).toList.sortBy(_._1).map((i, rows) => Order(i, rows.head._2, rows.map(_._4), OrderState.valueOf(rows.head._3))))

  // Резерв: каждая строка уменьшает остаток, только если его хватает; иначе — ошибка и откат всей транзакции.
  // Предусловие qty > 0 проверяется здесь: с отрицательным количеством тот же UPDATE увеличил бы остаток.
  def reserve(items: List[Line]): ConnectionIO[Unit] =
    items.find(_.qty <= 0).fold(FC.unit)(l => FC.raiseError(IllegalArgumentException(s"qty must be positive: ${l.sku}"))) *>
    items.traverse_ { l =>
      sql"update stock set available = available - ${l.qty} where sku = ${l.sku} and available >= ${l.qty}".update.run
        .flatMap(n => if n == 1 then FC.unit else FC.raiseError(IllegalStateException(s"out of stock: ${l.sku}")))
    }

  def available(sku: String): ConnectionIO[Int] = sql"select available from stock where sku = $sku".query[Int].unique

  // Опечатка в имени столбца: строка SQL компилируется, ошибка — только у базы.
  val typo: Query0[String] = sql"select custmer from orders where id = 1".query[String]
  // Столбец text читается как Long: компилируется, расходится с базой.
  val wrongType: Query0[Long] = sql"select customer from orders where id = 1".query[Long]
  val correct: Query0[String] = sql"select customer from orders where id = 1".query[String]
