enum class State { Created, Reserved, Paid, Shipped }

// Shipped не разобран: when-оператор по enum.
fun name(s: State) {
    when (s) {
        State.Created -> println("created")
        State.Reserved -> println("reserved")
        State.Paid -> println("paid")
    }
}
