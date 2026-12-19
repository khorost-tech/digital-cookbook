import shop.Line
import shop.foundations.{OrderRow, Repository}

// Записать в хранилище свою строку «оплачен» и прочитать её как заказ.
def forged(lines: List[Line]) =
  val repo = Repository.open()
  repo.putRaw(OrderRow(1L, "alice", lines, "Paid"))
  repo.load(1L)
