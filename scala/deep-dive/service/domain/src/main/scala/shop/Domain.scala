package shop

// Предметная область серии: заказ проходит состояния, команды двигают его по ним,
// склад резервирует товар. Чистые функции, без эффектов: эффектные слои — в модулях ce, zio, quill.

enum OrderState:
  case Created, Reserved, Paid, Shipped, Cancelled

final case class Line(sku: String, qty: Int, priceCents: Long)

final case class Order(id: Long, customer: String, lines: List[Line], state: OrderState):
  def totalCents: Long = lines.map(l => l.qty * l.priceCents).sum

enum Command:
  case Reserve
  case Pay(amountCents: Long)
  case Ship(trackingCode: String)
  case Cancel(reason: String)

enum Rejection:
  case WrongState(state: OrderState, command: String)
  case AmountMismatch(expected: Long, actual: Long)
  case OutOfStock(sku: String, wanted: Int, available: Int)
  case Invalid(message: String)

final case class Stock(available: Map[String, Int]):
  def reserve(lines: List[Line]): Either[Rejection, Stock] =
    lines.foldLeft[Either[Rejection, Stock]](Right(this)) { (acc, line) =>
      acc.flatMap { s =>
        val have = s.available.getOrElse(line.sku, 0)
        if have < line.qty then Left(Rejection.OutOfStock(line.sku, line.qty, have))
        else Right(Stock(s.available.updated(line.sku, have - line.qty)))
      }
    }

  def release(lines: List[Line]): Stock =
    Stock(lines.foldLeft(available)((m, l) => m.updated(l.sku, m.getOrElse(l.sku, 0) + l.qty)))

object Orders:
  def validate(order: Order): Either[Rejection, Order] =
    if order.customer.isBlank then Left(Rejection.Invalid("customer is empty"))
    else if order.lines.isEmpty then Left(Rejection.Invalid("order has no lines"))
    else
      order.lines.find(l => l.qty <= 0 || l.priceCents < 0) match
        case Some(l) => Left(Rejection.Invalid(s"bad line ${l.sku}"))
        case None    => Right(order)

  def apply(order: Order, stock: Stock, command: Command): Either[Rejection, (Order, Stock)] =
    (order.state, command) match
      case (OrderState.Created, Command.Reserve) =>
        stock.reserve(order.lines).map(s => (order.copy(state = OrderState.Reserved), s))
      case (OrderState.Reserved, Command.Pay(amount)) =>
        if amount == order.totalCents then Right((order.copy(state = OrderState.Paid), stock))
        else Left(Rejection.AmountMismatch(order.totalCents, amount))
      case (OrderState.Paid, Command.Ship(code)) =>
        if code.isBlank then Left(Rejection.Invalid("tracking code is empty"))
        else Right((order.copy(state = OrderState.Shipped), stock))
      case (OrderState.Created, Command.Cancel(_)) =>
        Right((order.copy(state = OrderState.Cancelled), stock))
      case (OrderState.Reserved | OrderState.Paid, Command.Cancel(_)) =>
        Right((order.copy(state = OrderState.Cancelled), stock.release(order.lines)))
      case (state, cmd) =>
        Left(Rejection.WrongState(state, cmd.productPrefix))

  def describe(r: Rejection): String = r match
    case Rejection.WrongState(state, command)   => s"command $command is not allowed in state $state"
    case Rejection.AmountMismatch(exp, act)     => s"expected $exp cents, got $act"
    case Rejection.OutOfStock(sku, wanted, has) => s"$sku: wanted $wanted, available $has"
    case Rejection.Invalid(message)             => message

  def toJson(o: Order): String =
    val lines = o.lines.map(l => s"""{"sku":"${l.sku}","qty":${l.qty},"priceCents":${l.priceCents}}""").mkString(",")
    s"""{"id":${o.id},"customer":"${o.customer}","state":"${o.state}","totalCents":${o.totalCents},"lines":[$lines]}"""

object Sample:
  val order: Order = Order(1, "alice", List(Line("sku-1", 2, 1500), Line("sku-2", 1, 4200)), OrderState.Created)
  val stock: Stock = Stock(Map("sku-1" -> 10, "sku-2" -> 5))

  // Один и тот же путь заказа во всех вариантах сервиса: резерв, оплата, отгрузка.
  def walk(): Order =
    val steps = List(Command.Reserve, Command.Pay(order.totalCents), Command.Ship("TRK-1"))
    steps.foldLeft[Either[Rejection, (Order, Stock)]](Right((order, stock))) { (acc, c) =>
      acc.flatMap((o, s) => Orders.apply(o, s, c))
    } match
      case Right((o, _)) => o
      case Left(r)       => throw IllegalStateException(Orders.describe(r))
