import shop.OrderState
import shop.foundations.Typed.AnyOrder

// Записать состояние обратно в базу; отменённый заказ забыт.
def stateForRow(o: AnyOrder): OrderState = o match
  case AnyOrder.New(_)     => OrderState.Created
  case AnyOrder.Held(_)    => OrderState.Reserved
  case AnyOrder.Settled(_) => OrderState.Paid
  case AnyOrder.Done(_)    => OrderState.Shipped
