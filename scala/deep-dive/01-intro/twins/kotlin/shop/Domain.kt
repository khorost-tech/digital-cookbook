package shop

// Близнец service/domain на Kotlin 2.4: та же предметная область, те же правила, тот же JSON.

enum class OrderState { Created, Reserved, Paid, Shipped, Cancelled }

data class Line(val sku: String, val qty: Int, val priceCents: Long)

data class Order(val id: Long, val customer: String, val lines: List<Line>, val state: OrderState) {
    val totalCents: Long get() = lines.sumOf { it.qty * it.priceCents }
}

sealed interface Command {
    data object Reserve : Command
    data class Pay(val amountCents: Long) : Command
    data class Ship(val trackingCode: String) : Command
    data class Cancel(val reason: String) : Command
}

sealed interface Rejection {
    data class WrongState(val state: OrderState, val command: String) : Rejection
    data class AmountMismatch(val expected: Long, val actual: Long) : Rejection
    data class OutOfStock(val sku: String, val wanted: Int, val available: Int) : Rejection
    data class Invalid(val message: String) : Rejection
}

sealed interface Outcome<out T> {
    data class Ok<T>(val value: T) : Outcome<T>
    data class Err(val rejection: Rejection) : Outcome<Nothing>
}

data class Stock(val available: Map<String, Int>) {
    fun reserve(lines: List<Line>): Outcome<Stock> {
        val left = available.toMutableMap()
        for (l in lines) {
            val have = left[l.sku] ?: 0
            if (have < l.qty) return Outcome.Err(Rejection.OutOfStock(l.sku, l.qty, have))
            left[l.sku] = have - l.qty
        }
        return Outcome.Ok(Stock(left.toMap()))
    }

    fun release(lines: List<Line>): Stock =
        Stock(lines.fold(available) { m, l -> m + (l.sku to (m[l.sku] ?: 0) + l.qty) })
}

object Orders {
    fun validate(order: Order): Outcome<Order> = when {
        order.customer.isBlank() -> Outcome.Err(Rejection.Invalid("customer is empty"))
        order.lines.isEmpty() -> Outcome.Err(Rejection.Invalid("order has no lines"))
        else -> order.lines.firstOrNull { it.qty <= 0 || it.priceCents < 0 }
            ?.let { Outcome.Err(Rejection.Invalid("bad line ${it.sku}")) } ?: Outcome.Ok(order)
    }

    fun apply(order: Order, stock: Stock, command: Command): Outcome<Pair<Order, Stock>> {
        val st = order.state
        return when (command) {
            is Command.Reserve if st == OrderState.Created -> when (val r = stock.reserve(order.lines)) {
                is Outcome.Ok -> Outcome.Ok(order.copy(state = OrderState.Reserved) to r.value)
                is Outcome.Err -> r
            }
            is Command.Pay if st == OrderState.Reserved ->
                if (command.amountCents == order.totalCents) Outcome.Ok(order.copy(state = OrderState.Paid) to stock)
                else Outcome.Err(Rejection.AmountMismatch(order.totalCents, command.amountCents))
            is Command.Ship if st == OrderState.Paid ->
                if (command.trackingCode.isBlank()) Outcome.Err(Rejection.Invalid("tracking code is empty"))
                else Outcome.Ok(order.copy(state = OrderState.Shipped) to stock)
            is Command.Cancel if st == OrderState.Created -> Outcome.Ok(order.copy(state = OrderState.Cancelled) to stock)
            is Command.Cancel if st == OrderState.Reserved || st == OrderState.Paid ->
                Outcome.Ok(order.copy(state = OrderState.Cancelled) to stock.release(order.lines))
            else -> Outcome.Err(Rejection.WrongState(st, command::class.java.simpleName))
        }
    }

    fun describe(r: Rejection): String = when (r) {
        is Rejection.WrongState -> "command ${r.command} is not allowed in state ${r.state}"
        is Rejection.AmountMismatch -> "expected ${r.expected} cents, got ${r.actual}"
        is Rejection.OutOfStock -> "${r.sku}: wanted ${r.wanted}, available ${r.available}"
        is Rejection.Invalid -> r.message
    }

    fun toJson(o: Order): String {
        val lines = o.lines.joinToString(",") { """{"sku":"${it.sku}","qty":${it.qty},"priceCents":${it.priceCents}}""" }
        return """{"id":${o.id},"customer":"${o.customer}","state":"${o.state}","totalCents":${o.totalCents},"lines":[$lines]}"""
    }
}

object Sample {
    val order = Order(1, "alice", listOf(Line("sku-1", 2, 1500), Line("sku-2", 1, 4200)), OrderState.Created)
    val stock = Stock(mapOf("sku-1" to 10, "sku-2" to 5))

    // Один и тот же путь заказа во всех вариантах сервиса: резерв, оплата, отгрузка.
    fun walk(): Order {
        val steps = listOf(Command.Reserve, Command.Pay(order.totalCents), Command.Ship("TRK-1"))
        val end = steps.fold<Command, Outcome<Pair<Order, Stock>>>(Outcome.Ok(order to stock)) { acc, c ->
            when (acc) {
                is Outcome.Ok -> Orders.apply(acc.value.first, acc.value.second, c)
                is Outcome.Err -> acc
            }
        }
        return when (end) {
            is Outcome.Ok -> end.value.first
            is Outcome.Err -> throw IllegalStateException(Orders.describe(end.rejection))
        }
    }
}
