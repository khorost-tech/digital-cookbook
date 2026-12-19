package shop.pack

// lazy val, собранный Scala 3.9: инициализация через VarHandle, без sun.misc.Unsafe. Контроль к сервисам,
// чьи библиотеки собраны старыми Scala 3 (поле OFFSET$ и LazyVals.getOffsetStatic → Unsafe.objectFieldOffset).
object Lazy:
  final class Holder:
    lazy val stamp: String = "v" + System.nanoTime()

  def main(args: Array[String]): Unit =
    println(s"""{"probe":"lazy","ok":${Holder().stamp.startsWith("v")}}""")
