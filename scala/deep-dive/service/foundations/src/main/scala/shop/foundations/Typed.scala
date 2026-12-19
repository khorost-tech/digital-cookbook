package shop.foundations

import shop.{Line, OrderState, Rejection, Stock}

// Тот же заказ, что в shop.Orders, но состояние — параметр типа. Переход принимает только заказ
// в допустимом состоянии, поэтому «отгрузить неоплаченный» — ошибка компиляции, а не Left(WrongState).
object Typed:
  sealed trait Status
  sealed trait Created extends Status
  sealed trait Reserved extends Status
  sealed trait Paid extends Status
  sealed trait Shipped extends Status
  sealed trait Cancelled extends Status

  // Обычный класс, а не case class: у case class компилятор выводит Mirror, и Mirror.fromProduct
  // создаёт значение в обход закрытого конструктора (см. LeakyOrder). Конструктор и смена состояния
  // доступны только внутри Typed. Параметр S стирается, поэтому заказ ещё и несёт фактическое состояние
  // значением: Mirror обёртки (AnyOrder.Settled, свой case class) примет Order[Created] вместо Order[Paid],
  // и только это поле позволяет переходам и репозиторию заметить подмену во время выполнения.
  final class Order[S <: Status] private[Typed] (val id: Long, val customer: String, val lines: List[Line],
                                                 private[Typed] val actual: OrderState):
    def totalCents: Long = lines.map(l => l.qty * l.priceCents).sum
    private[Typed] def to[T <: Status](next: OrderState): Order[T] = new Order[T](id, customer, lines, next)

  def create(id: Long, customer: String, lines: List[Line]): Order[Created] = new Order(id, customer, lines, OrderState.Created)

  // Проверка во время выполнения: обычный вызов её не заметит — тип уже гарантировал состояние, —
  // а подделку через Mirror обёртки остановит.
  private def expect(o: Order[?], state: OrderState, command: String): Either[Rejection, Unit] =
    if o.actual == state then Right(()) else Left(Rejection.WrongState(o.actual, command))

  def reserve(o: Order[Created], stock: Stock): Either[Rejection, (Order[Reserved], Stock)] =
    expect(o, OrderState.Created, "Reserve").flatMap(_ => stock.reserve(o.lines).map(s => (o.to[Reserved](OrderState.Reserved), s)))

  def pay(o: Order[Reserved], amountCents: Long): Either[Rejection, Order[Paid]] =
    expect(o, OrderState.Reserved, "Pay").flatMap { _ =>
      if amountCents == o.totalCents then Right(o.to[Paid](OrderState.Paid))
      else Left(Rejection.AmountMismatch(o.totalCents, amountCents))
    }

  def ship(o: Order[Paid], trackingCode: String): Either[Rejection, Order[Shipped]] =
    expect(o, OrderState.Paid, "Ship").flatMap { _ =>
      if trackingCode.isBlank then Left(Rejection.Invalid("tracking code is empty"))
      else Right(o.to[Shipped](OrderState.Shipped))
    }

  def cancelNew(o: Order[Created]): Either[Rejection, Order[Cancelled]] =
    expect(o, OrderState.Created, "Cancel").map(_ => o.to[Cancelled](OrderState.Cancelled))

  def cancelHeld[S <: Reserved | Paid](o: Order[S], stock: Stock): Either[Rejection, (Order[Cancelled], Stock)] =
    if o.actual == OrderState.Reserved || o.actual == OrderState.Paid then
      Right((o.to[Cancelled](OrderState.Cancelled), stock.release(o.lines)))
    else Left(Rejection.WrongState(o.actual, "Cancel"))

  // Фактическое состояние заказа во время выполнения — для репозитория и проверок.
  def actualState(o: Order[?]): OrderState = o.actual

  // Граница: из базы и из HTTP приходит состояние-значение, тип восстанавливается разбором при выполнении.
  // Восстановление — доверенная операция: оно закрыто внутри пакета, снаружи им пользуется только Repository,
  // который читает состояние, записанное переходами этой модели. Ограничения доступа — на уровне Scala:
  // в байткоде конструктор и to публичны, и из Java они доступны.
  enum AnyOrder:
    case New(o: Order[Created])
    case Held(o: Order[Reserved])
    case Settled(o: Order[Paid])
    case Done(o: Order[Shipped])
    case Void(o: Order[Cancelled])

  private[foundations] def fromRow(id: Long, customer: String, lines: List[Line], state: OrderState): AnyOrder = state match
    case OrderState.Created   => AnyOrder.New(new Order(id, customer, lines, state))
    case OrderState.Reserved  => AnyOrder.Held(new Order(id, customer, lines, state))
    case OrderState.Paid      => AnyOrder.Settled(new Order(id, customer, lines, state))
    case OrderState.Shipped   => AnyOrder.Done(new Order(id, customer, lines, state))
    case OrderState.Cancelled => AnyOrder.Void(new Order(id, customer, lines, state))

  def orderOf(o: AnyOrder): Order[? <: Status] = o match
    case AnyOrder.New(x)     => x
    case AnyOrder.Held(x)    => x
    case AnyOrder.Settled(x) => x
    case AnyOrder.Done(x)    => x
    case AnyOrder.Void(x)    => x

  def stateOf(o: AnyOrder): OrderState = o match
    case AnyOrder.New(_)     => OrderState.Created
    case AnyOrder.Held(_)    => OrderState.Reserved
    case AnyOrder.Settled(_) => OrderState.Paid
    case AnyOrder.Done(_)    => OrderState.Shipped
    case AnyOrder.Void(_)    => OrderState.Cancelled

  // Команда из HTTP: какой переход допустим, решается при выполнении — общая ветка возвращается.
  def handle(o: AnyOrder, stock: Stock, command: shop.Command): Either[Rejection, (AnyOrder, Stock)] =
    (o, command) match
      case (AnyOrder.New(x), shop.Command.Reserve)        => reserve(x, stock).map((r, s) => (AnyOrder.Held(r), s))
      case (AnyOrder.Held(x), shop.Command.Pay(amount))   => pay(x, amount).map(p => (AnyOrder.Settled(p), stock))
      case (AnyOrder.Settled(x), shop.Command.Ship(code)) => ship(x, code).map(d => (AnyOrder.Done(d), stock))
      case (AnyOrder.New(x), shop.Command.Cancel(_))      => cancelNew(x).map(c => (AnyOrder.Void(c), stock))
      case (AnyOrder.Held(x), shop.Command.Cancel(_))     => cancelHeld(x, stock).map((c, s) => (AnyOrder.Void(c), s))
      case (AnyOrder.Settled(x), shop.Command.Cancel(_))  => cancelHeld(x, stock).map((c, s) => (AnyOrder.Void(c), s))
      // Состояние в отказе — фактическое, а не вариант обёртки: у подделки через Mirror они расходятся.
      case (other, cmd)                                   => Left(Rejection.WrongState(actualState(orderOf(other)), cmd.productPrefix))

// Учебный контрпример: case class с закрытым конструктором. new и copy снаружи закрыты,
// но компилятор выводит Mirror.ProductOf, и Mirror.fromProduct создаёт значение в обход конструктора.
final case class LeakyOrder[S <: Typed.Status] private[foundations] (id: Long, customer: String, lines: List[Line])

// Строка таблицы заказов: состояние — текст, как его хранит база.
final case class OrderRow(id: Long, customer: String, lines: List[Line], state: String)

// Доверенная граница восстановления. Снаружи — только load(id) и save(AnyOrder): строку читает сам
// репозиторий, а записать в него можно лишь заказ, полученный переходами модели. Разбор строки закрыт.
final class Repository private[foundations] ():
  private val rows = scala.collection.mutable.Map.empty[Long, OrderRow]

  // Вариант обёртки сверяется с фактическим состоянием заказа: Settled(Order[Created]), собранный через Mirror, не сохранится.
  def save(o: Typed.AnyOrder): Either[Rejection, Unit] =
    val x = Typed.orderOf(o)
    if Typed.actualState(x) != Typed.stateOf(o) then Left(Rejection.WrongState(Typed.actualState(x), "Save as " + Typed.stateOf(o)))
    else Right(rows(x.id) = OrderRow(x.id, x.customer, x.lines, Typed.actualState(x).toString))

  def load(id: Long): Either[Rejection, Typed.AnyOrder] =
    rows.get(id).toRight(Rejection.Invalid(s"no order $id")).flatMap(parse)

  // Строка, исправленная в базе руками, — для проверки отказа на неизвестный статус.
  private[foundations] def putRaw(row: OrderRow): Unit = rows(row.id) = row

  private def parse(row: OrderRow): Either[Rejection, Typed.AnyOrder] =
    OrderState.values.find(_.toString == row.state) match
      case Some(state) => Right(Typed.fromRow(row.id, row.customer, row.lines, state))
      case None        => Left(Rejection.Invalid(s"unknown order state ${row.state}"))

object Repository:
  def open(): Repository = new Repository()
