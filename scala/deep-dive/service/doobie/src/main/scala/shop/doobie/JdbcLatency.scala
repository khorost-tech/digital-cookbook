package shop.doobie

import cats.effect.{IO, IOApp}

// Ориентир: те же два запроса на голом JDBC через тот же пул Hikari, без библиотеки поверх. Собирает тот же
// Order со строками, что и Repo. Соединение — одно на вызов, в автокоммите, без транзакции.
object JdbcLatency extends IOApp.Simple:
  def findOrder(ds: javax.sql.DataSource, id: Long): Option[shop.Order] =
    val c = ds.getConnection
    try
      val o = c.prepareStatement("select id, customer, state from orders where id = ?")
      o.setLong(1, id)
      val r = o.executeQuery()
      if !r.next() then None
      else
        val (oid, customer, state) = (r.getLong(1), r.getString(2), r.getString(3))
        val l = c.prepareStatement("select sku, qty, price_cents from order_lines where order_id = ? order by sku")
        l.setLong(1, id)
        val rl = l.executeQuery()
        val lines = List.newBuilder[shop.Line]
        while rl.next() do lines += shop.Line(rl.getString(1), rl.getInt(2), rl.getLong(3))
        Some(shop.Order(oid, customer, lines.result(), shop.OrderState.valueOf(state)))
    finally c.close()

  def run: IO[Unit] = Main.transactor.use { xa =>
    val ds = xa.kernel
    val batch = IO.blocking((1 to Latency.Batch).foreach(i => findOrder(ds, (i % 100 + 1).toLong)))
    Bench.measure("jdbc", IO.monotonic.flatMap(t0 => batch *> IO.monotonic.map(t1 => (t1 - t0).toNanos.toDouble / Latency.Batch / 1000)))
  }
