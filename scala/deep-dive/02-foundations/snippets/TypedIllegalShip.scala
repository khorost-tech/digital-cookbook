import shop.foundations.Typed

// Отгрузить только что созданный заказ: ship принимает лишь Order[Paid].
def attempt = Typed.ship(Typed.create(1, "alice", Nil), "TRK-1")
