package shop.quill

import io.getquill.*
import io.getquill.jdbczio.Quill
import java.sql.SQLException
import shop.{Line, Order, OrderState}
import zio.*

// Строки таблиц: имена классов и полей становятся именами таблиц и столбцов (SnakeCase).
final case class Orders(id: Long, customer: String, state: String)
final case class OrderLines(orderId: Long, sku: String, qty: Int, priceCents: Long)
final case class Stock(sku: String, available: Int)

// Слой данных на Quill: запрос — цитата (quote) над case class'ами, SQL строится при компиляции.
final class Repo(quill: Quill.Postgres[SnakeCase]):
  import quill.*

  private inline def linesOf = quote((orderId: Long) => query[OrderLines].filter(_.orderId == orderId).sortBy(_.sku))

  def lines(orderId: Long): IO[SQLException, List[Line]] =
    run(linesOf(lift(orderId))).map(_.map(l => Line(l.sku, l.qty, l.priceCents)))

  def findOrder(id: Long): IO[SQLException, Option[Order]] =
    for
      head  <- run(query[Orders].filter(_.id == lift(id))).map(_.headOption)
      items <- lines(id)
    yield head.map(o => Order(o.id, o.customer, items, OrderState.valueOf(o.state)))

  // N+1: список заказов одним запросом, строки — отдельным запросом на каждый заказ.
  def ordersNPlusOne(limit: Int): IO[SQLException, List[Order]] =
    run(query[Orders].sortBy(_.id).take(lift(limit))).flatMap(os =>
      ZIO.foreach(os)(o => lines(o.id).map(items => Order(o.id, o.customer, items, OrderState.valueOf(o.state)))))

  // Одним запросом: LEFT JOIN — заказ без строк остаётся с пустым списком; группировка в памяти.
  def ordersJoined(limit: Int): IO[SQLException, List[Order]] =
    run(quote {
      for
        o <- query[Orders].sortBy(_.id).take(lift(limit))
        l <- query[OrderLines].leftJoin(l => l.orderId == o.id)
      yield (o, l)
    }).map(rows => rows.groupBy(_._1.id).toList.sortBy(_._1).map { (_, rs) =>
      val o = rs.head._1
      Order(o.id, o.customer, rs.flatMap(_._2).sortBy(_.sku).map(l => Line(l.sku, l.qty, l.priceCents)), OrderState.valueOf(o.state))
    })

  // Контрпример: INNER JOIN теряет заказ без строк уже после выбора страницы.
  def ordersInnerJoined(limit: Int): IO[SQLException, List[Order]] =
    run(quote {
      for
        o <- query[Orders].sortBy(_.id).take(lift(limit))
        l <- query[OrderLines].join(l => l.orderId == o.id)
      yield (o, l)
    }).map(rows => rows.groupBy(_._1.id).toList.sortBy(_._1).map { (_, rs) =>
      val o = rs.head._1
      Order(o.id, o.customer, rs.map(_._2).sortBy(_.sku).map(l => Line(l.sku, l.qty, l.priceCents)), OrderState.valueOf(o.state))
    })

  // Модель верна, а отображение поля на столбец — нет: Quill строит SQL по модели, схему проверяет база.
  def mappedTypo: IO[SQLException, List[Orders]] =
    run(querySchema[Orders]("orders", _.customer -> "custmer").filter(_.id == lift(1L)))

  // Резерв: каждая строка уменьшает остаток, только если его хватает; иначе — ошибка и откат всей транзакции.
  // Предусловие qty > 0 проверяется здесь: с отрицательным количеством тот же UPDATE увеличил бы остаток.
  def reserve(items: List[Line]): ZIO[Any, Throwable, Unit] =
    ZIO.foreachDiscard(items.find(_.qty <= 0))(l => ZIO.fail(IllegalArgumentException(s"qty must be positive: ${l.sku}"))) *>
    transaction {
      ZIO.foreachDiscard(items) { l =>
        run(query[Stock].filter(s => s.sku == lift(l.sku) && s.available >= lift(l.qty))
          .update(s => s.available -> (s.available - lift(l.qty))))
          .flatMap(n => ZIO.fail(IllegalStateException(s"out of stock: ${l.sku}")).unless(n == 1L))
      }
    }

  def available(sku: String): IO[SQLException, Int] =
    run(query[Stock].filter(_.sku == lift(sku)).map(_.available)).map(_.head)

object Repo:
  val layer: ZLayer[Quill.Postgres[SnakeCase], Nothing, Repo] = ZLayer.fromFunction(Repo(_))
