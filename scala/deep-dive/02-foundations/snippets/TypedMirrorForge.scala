import scala.deriving.Mirror
import shop.foundations.Typed

// Создать оплаченный заказ через Mirror, минуя pay.
def forged: Typed.Order[Typed.Paid] =
  summon[Mirror.ProductOf[Typed.Order[Typed.Paid]]].fromProduct((1L, "alice", Nil))
