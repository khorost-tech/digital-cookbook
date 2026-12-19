sealed interface Cmd
data object Reserve : Cmd
data class Pay(val cents: Long) : Cmd
data class Ship(val code: String) : Cmd
enum class State { Created, Reserved, Paid, Shipped }

// Контроль: всё разобрано.
fun name(c: Cmd): String = when (c) {
    is Reserve -> "reserve"
    is Pay -> "pay"
    is Ship -> "ship"
}

fun name(s: State): String = when (s) {
    State.Created -> "created"
    State.Reserved -> "reserved"
    State.Paid -> "paid"
    State.Shipped -> "shipped"
}
