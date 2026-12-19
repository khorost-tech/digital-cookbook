package shop.effects

import java.util.concurrent.atomic.AtomicInteger

// Счётчики сценария: соединения со складом (взято и возвращено), записанные резервы и фиксации оплаты.
// Сценарий одинаковый для Cats Effect, ZIO и Future; различается только то, что успевает произойти.
final class Ledger:
  val acquired = AtomicInteger()
  val released = AtomicInteger()
  val reserved = AtomicInteger()
  val committed = AtomicInteger()
  val evaluated = AtomicInteger()
  val cancelled = AtomicInteger()

  def snapshot: String =
    s"""{"acquired":${acquired.get},"released":${released.get},"reserved":${reserved.get},"committed":${committed.get},"evaluated":${evaluated.get},"cancelled":${cancelled.get}}"""

object Report:
  def line(runtime: String, check: String, ledger: Ledger, extra: String = ""): String =
    val tail = if extra.isEmpty then "" else "," + extra
    s"""{"runtime":"$runtime","check":"$check","ledger":${ledger.snapshot}$tail}"""

  def quote(s: String): String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\""
