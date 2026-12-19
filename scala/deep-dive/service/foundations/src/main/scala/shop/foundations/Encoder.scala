package shop.foundations

import scala.compiletime.{constValueTuple, summonAll}
import scala.deriving.Mirror
import shop.{Line, OrderState}

// Свой typeclass: JSON-кодировщик. Экземпляры для case class выводятся компилятором через Mirror
// (derives Encoder или Encoder.derived), для базовых типов и OrderState — заданы руками.
trait Encoder[A]:
  def encode(a: A): String

object Encoder:
  // Строка JSON по RFC 8259: кавычка, обратная косая и управляющие символы экранируются.
  def quote(s: String): String =
    val b = StringBuilder("\"")
    s.foreach {
      case '"'            => b ++= "\\\""
      case '\\'           => b ++= "\\\\"
      case '\n'           => b ++= "\\n"
      case c if c < ' '   => b ++= f"\\u${c.toInt}%04x"
      case c              => b += c
    }
    b += '"'
    b.toString

  given Encoder[Int] = _.toString
  given Encoder[Long] = _.toString
  given Encoder[String] = s => quote(s)
  given Encoder[OrderState] = s => quote(s.toString)
  given [A](using e: Encoder[A]): Encoder[List[A]] = xs => xs.map(e.encode).mkString("[", ",", "]")

  inline def derived[A](using m: Mirror.ProductOf[A]): Encoder[A] =
    val labels = constValueTuple[m.MirroredElemLabels].toList.asInstanceOf[List[String]]
    val encoders = summonAll[Tuple.Map[m.MirroredElemTypes, Encoder]].toList.asInstanceOf[List[Encoder[Any]]]
    a => labels.zip(encoders).zip(a.asInstanceOf[Product].productIterator)
      .map { case ((label, enc), value) => quote(label) + ":" + enc.encode(value) }
      .mkString("{", ",", "}")

  given Encoder[Line] = derived

// Представление заказа для ответа API: тот же JSON, что Orders.toJson пишет руками.
final case class OrderView(id: Long, customer: String, state: OrderState, totalCents: Long, lines: List[Line])
    derives Encoder

object OrderView:
  def of(o: shop.Order): OrderView = OrderView(o.id, o.customer, o.state, o.totalCents, o.lines)

// Тот же кодировщик строки заказа, написанный руками, и функция, которой он нужен через using.
// Сервис пользуется выведенным экземпляром из компаньона Encoder; этот — пример ручного given.
object Manual:
  given lineEncoder: Encoder[Line] = l =>
    "{" + "\"sku\":" + Encoder.quote(l.sku) + ",\"qty\":" + l.qty + ",\"priceCents\":" + l.priceCents + "}"

def render[A](a: A)(using e: Encoder[A]): String = e.encode(a)
