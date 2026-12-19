sealed interface Cmd
data object Reserve : Cmd
data class Pay(val cents: Long) : Cmd
data class Ship(val code: String) : Cmd

// Ship не разобран: when-оператор по sealed-иерархии.
fun name(c: Cmd) {
    when (c) {
        is Reserve -> println("reserve")
        is Pay -> println("pay")
    }
}
