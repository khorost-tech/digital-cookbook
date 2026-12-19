import shop.{Line, Stock}
import shop.foundations.Typed

// Контроль: допустимый путь компилируется.
def walk(lines: List[Line], stock: Stock) =
  for
    (r, _) <- Typed.reserve(Typed.create(1, "alice", lines), stock)
    p      <- Typed.pay(r, r.totalCents)
    d      <- Typed.ship(p, "TRK-1")
  yield d
