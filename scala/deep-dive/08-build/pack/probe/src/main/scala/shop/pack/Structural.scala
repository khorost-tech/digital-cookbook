package shop.pack

import scala.reflect.Selectable.reflectiveSelectable

// Структурный тип: вызов line.qty идёт через Java-рефлексию (getMethod) — в native image метода может не оказаться.
object Structural:
  final class Line(val sku: String, val qty: Int)

  def units(lines: List[{ def qty: Int }]): Int = lines.map(_.qty).sum

  def main(args: Array[String]): Unit =
    val result =
      try s""""ok":true,"units":${units(List(Line("sku-1", 2), Line("sku-2", 1)))}"""
      catch case e: Throwable => s""""ok":false,"error":"${e.getClass.getName}""""
    println(s"""{"probe":"structural",$result}""")
