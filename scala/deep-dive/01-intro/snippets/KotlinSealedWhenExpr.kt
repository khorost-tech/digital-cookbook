sealed interface Cmd
data object Reserve : Cmd
data class Pay(val cents: Long) : Cmd
data class Ship(val code: String) : Cmd

// Ship не разобран: when-выражение по sealed-иерархии.
fun name(c: Cmd): String = when (c) {
    is Reserve -> "reserve"
    is Pay -> "pay"
}
