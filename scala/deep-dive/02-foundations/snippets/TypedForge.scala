import shop.foundations.Typed

// Создать оплаченный заказ в обход pay: конструктор закрыт за пределами пакета.
def forged: Typed.Order[Typed.Paid] = new Typed.Order[Typed.Paid](1, "alice", Nil)
