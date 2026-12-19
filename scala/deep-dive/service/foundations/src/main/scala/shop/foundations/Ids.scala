package shop.foundations

// Идентификаторы и деньги без обёрток во время выполнения: снаружи Ids это разные типы,
// внутри — String и Long. Рядом для сравнения — псевдоним, case class и value class.
object Ids:
  opaque type Sku = String
  opaque type CustomerId = String
  opaque type Cents = Long

  object Sku:
    def apply(s: String): Sku = s
  object CustomerId:
    def apply(s: String): CustomerId = s
  object Cents:
    def apply(c: Long): Cents = c

  extension (c: Cents)
    def value: Long = c
    def +(other: Cents): Cents = c + other

  type SkuAlias = String
  type CustomerAlias = String

final case class CentsBox(value: Long)
final case class SkuBox(value: String)
final class CentsVal(val value: Long) extends AnyVal
