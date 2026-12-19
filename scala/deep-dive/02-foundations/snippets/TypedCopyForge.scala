import shop.foundations.Typed

// Перевести созданный заказ в оплаченный через copy, минуя pay.
def forged(o: Typed.Order[Typed.Created]): Typed.Order[Typed.Paid] = o.copy[Typed.Paid]()
