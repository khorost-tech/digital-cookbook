import scala.deriving.Mirror
import shop.foundations.Typed

// Собрать «оплаченный» вариант границы из созданного заказа через Mirror обёртки.
def forged: Typed.AnyOrder =
  summon[Mirror.ProductOf[Typed.AnyOrder.Settled]].fromProduct(Tuple1(Typed.create(1L, "alice", Nil)))
