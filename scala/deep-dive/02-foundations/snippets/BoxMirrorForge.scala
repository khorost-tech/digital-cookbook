import scala.deriving.Mirror
import shop.foundations.Typed

// Своя обёртка вызывающего кода: её Mirror тоже принимает любой Order.
final case class Box(value: Typed.Order[Typed.Paid])

def forged: Typed.Order[Typed.Paid] =
  summon[Mirror.ProductOf[Box]].fromProduct(Tuple1(Typed.create(1L, "alice", Nil))).value
