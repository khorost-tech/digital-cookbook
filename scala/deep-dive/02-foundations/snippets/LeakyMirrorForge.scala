import scala.deriving.Mirror
import shop.foundations.{LeakyOrder, Typed}

// Тот же приём против case class с закрытым конструктором: new и copy закрыты, Mirror — нет.
def forged: LeakyOrder[Typed.Paid] =
  summon[Mirror.ProductOf[LeakyOrder[Typed.Paid]]].fromProduct((1L, "alice", Nil))
