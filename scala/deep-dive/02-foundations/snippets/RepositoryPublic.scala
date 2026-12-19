import shop.Line
import shop.foundations.{Repository, Typed}

// Контроль: публичный путь — сохранить заказ, полученный переходами, и прочитать по номеру.
def roundTrip(lines: List[Line]) =
  val repo = Repository.open()
  repo.save(Typed.AnyOrder.New(Typed.create(1L, "alice", lines)))
  repo.load(1L)
