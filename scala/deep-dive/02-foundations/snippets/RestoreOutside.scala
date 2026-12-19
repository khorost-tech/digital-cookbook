import shop.OrderState
import shop.foundations.Typed

// Восстановить «оплаченный» заказ из произвольного состояния снаружи доверенной границы.
def forged = Typed.fromRow(1, "alice", Nil, OrderState.Paid)
