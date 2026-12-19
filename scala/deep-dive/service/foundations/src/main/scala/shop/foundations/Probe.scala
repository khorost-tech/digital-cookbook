package shop.foundations

import com.sun.management.ThreadMXBean
import java.lang.management.ManagementFactory
import scala.deriving.Mirror
import shop.{Command, OrderState, Orders, Sample}
import shop.foundations.Ids.{Cents, Sku, value}

// Обёртка вызывающего кода: её Mirror, как и Mirror AnyOrder.Settled, примет любой Order.
final case class ForgeBox(value: Typed.Order[Typed.Paid])

// Проверки, которым нужен запуск, — строка JSON на каждую. Числа выделений — байты на элемент.
object Probe:
  private val mx = ManagementFactory.getThreadMXBean.asInstanceOf[ThreadMXBean]
  private val N = 1_000_000

  // Наблюдаемый приёмник: каждая заполненная коллекция уходит сюда, и JIT не может её выбросить.
  @volatile var sink: AnyRef = null

  private def allocated(body: => Long): (Long, Long) =
    val id = Thread.currentThread.threadId
    val before = mx.getThreadAllocatedBytes(id)
    val checksum = body
    (mx.getThreadAllocatedBytes(id) - before, checksum)

  // Третий прогон — после прогрева: первый тянет загрузку классов и прочие разовые выделения.
  private def perElement(body: => Long): (Double, Long) =
    allocated(body); allocated(body)
    val (bytes, checksum) = allocated(body)
    (bytes.toDouble / N, checksum)

  private def q(s: String): String = Encoder.quote(s)

  def main(args: Array[String]): Unit =
    // Нетипизированная модель: переход проверяется при выполнении.
    val untyped = Orders.apply(Sample.order, Sample.stock, Command.Ship("TRK-1"))
    // Типизированная модель на границе: состояние пришло значением — проверка снова при выполнении.
    val repo = Repository.open()
    val saved = repo.save(Typed.AnyOrder.New(Typed.create(Sample.order.id, Sample.order.customer, Sample.order.lines)))
    val boundary = repo.load(Sample.order.id).flatMap(o => Typed.handle(o, Sample.stock, Command.Ship("TRK-1")))
    repo.putRaw(OrderRow(2, "bob", Sample.order.lines, "Refunded"))
    val unknown = repo.load(2)
    val missing = repo.load(42)
    // Подделка через Mirror обёрток: тип Order[Paid] стёрт, fromProduct принимает созданный заказ.
    val created3 = Typed.create(3, "eve", Sample.order.lines)
    val forgedWrapper = summon[Mirror.ProductOf[Typed.AnyOrder.Settled]].fromProduct(Tuple1(created3))
    val forgedSave = repo.save(forgedWrapper)
    val forgedShip = Typed.ship(forgedWrapper.o, "TRK-1")
    val forgedBox = summon[Mirror.ProductOf[ForgeBox]].fromProduct(Tuple1(created3))
    val boxShip = Typed.ship(forgedBox.value, "TRK-1")
    val forgedHandle = Typed.handle(forgedWrapper, Sample.stock, Command.Reserve)
    // Внутри типизированной модели — тот же путь, что Sample.walk.
    val walked = for
      (r, _) <- Typed.reserve(Typed.create(Sample.order.id, Sample.order.customer, Sample.order.lines), Sample.stock)
      p <- Typed.pay(r, Sample.order.totalCents)
      d <- Typed.ship(p, "TRK-1")
    yield d
    val created = Typed.create(1, "a", Nil)
    val shipped = walked.toOption.get
    val viewJson = summon[Encoder[OrderView]].encode(
      OrderView(shipped.id, shipped.customer, OrderState.Shipped, shipped.totalCents, shipped.lines))
    println("{\"probe\":\"typestate\",\"untyped\":" + q(untyped.left.map(Orders.describe).toString) +
      ",\"boundary\":" + q(boundary.left.map(Orders.describe).toString) +
      ",\"unknown_state\":" + q(unknown.left.map(Orders.describe).toString) +
      ",\"missing_id\":" + q(missing.left.map(Orders.describe).toString) +
      ",\"honest_save\":" + q(saved.toString) +
      ",\"forged_save\":" + q(forgedSave.left.map(Orders.describe).toString) +
      ",\"forged_ship\":" + q(forgedShip.left.map(Orders.describe).toString) +
      ",\"box_ship\":" + q(boxShip.left.map(Orders.describe).toString) +
      ",\"forged_handle\":" + q(forgedHandle.left.map(Orders.describe).toString) +
      ",\"typed_walk_json_matches\":" + (viewJson == Orders.toJson(Sample.walk())) +
      ",\"same_runtime_class\":" + (created.getClass == shipped.getClass) +
      ",\"runtime_class\":" + q(created.getClass.getName) + "}")

    val derived = summon[Encoder[OrderView]]
    val samples = List(Sample.order, Sample.walk())
    // Строки, которые JSON обязан экранировать: кавычка, обратная косая, перевод строки.
    val tricky = Sample.order.copy(customer = "Al\"ice \\ O'Neil\nline")
    println("{\"probe\":\"derivation\",\"matches_handwritten\":" +
      samples.forall(o => derived.encode(OrderView.of(o)) == Orders.toJson(o)) +
      ",\"sample\":" + q(derived.encode(OrderView.of(Sample.walk()))) +
      ",\"tricky_customer\":" + q(tricky.customer) +
      ",\"tricky_derived\":" + q(derived.encode(OrderView.of(tricky))) +
      ",\"tricky_handwritten\":" + q(Orders.toJson(tricky)) +
      ",\"manual_line\":" + q(render(Sample.order.lines.head)(using Manual.lineEncoder)) +
      ",\"derived_line\":" + q(render(Sample.order.lines.head)) + "}")

    // Заполнение — явными циклами: Array.tabulate и List.tabulate передают индекс через обобщённую Function1
    // и для ссылочного результата упаковывают каждый Int — это мерило бы библиотеку, а не представление.
    val base = 1_000_000_000L // вне кеша Long.valueOf, иначе упаковка не выделяет память
    val names = Array.tabulate(N)(i => "sku-" + i)
    val cases = List[(String, () => Long)](
      "array_long" -> (() => { val a = new Array[Long](N); var i = 0; while i < N do { a(i) = base + i; i += 1 }; sink = a; a(N - 1) }),
      "array_opaque" -> (() => { val a = new Array[Cents](N); var i = 0; while i < N do { a(i) = Cents(base + i); i += 1 }; sink = a; a(N - 1).value }),
      "array_case_class" -> (() => { val a = new Array[CentsBox](N); var i = 0; while i < N do { a(i) = CentsBox(base + i); i += 1 }; sink = a; a(N - 1).value }),
      "array_value_class" -> (() => { val a = new Array[CentsVal](N); var i = 0; while i < N do { a(i) = CentsVal(base + i); i += 1 }; sink = a; a(N - 1).value }),
      "list_long" -> (() => { var l: List[Long] = Nil; var i = 0; while i < N do { l = (base + i) :: l; i += 1 }; sink = l; l.head }),
      "list_opaque" -> (() => { var l: List[Cents] = Nil; var i = 0; while i < N do { l = Cents(base + i) :: l; i += 1 }; sink = l; l.head.value }),
      "list_case_class" -> (() => { var l: List[CentsBox] = Nil; var i = 0; while i < N do { l = CentsBox(base + i) :: l; i += 1 }; sink = l; l.head.value }),
      "list_value_class" -> (() => { var l: List[CentsVal] = Nil; var i = 0; while i < N do { l = CentsVal(base + i) :: l; i += 1 }; sink = l; l.head.value }),
      // Строки созданы заранее: меряется только представление поверх уже существующей строки.
      "array_string" -> (() => { val a = new Array[String](N); var i = 0; while i < N do { a(i) = names(i); i += 1 }; sink = a; a(N - 1).length.toLong }),
      "array_sku" -> (() => { val a = new Array[Sku](N); var i = 0; while i < N do { a(i) = Sku(names(i)); i += 1 }; sink = a; a(N - 1).toString.length.toLong }),
      "array_sku_box" -> (() => { val a = new Array[SkuBox](N); var i = 0; while i < N do { a(i) = SkuBox(names(i)); i += 1 }; sink = a; a(N - 1).value.length.toLong }),
      "list_string" -> (() => { var l: List[String] = Nil; var i = 0; while i < N do { l = names(i) :: l; i += 1 }; sink = l; l.head.length.toLong }),
      "list_sku" -> (() => { var l: List[Sku] = Nil; var i = 0; while i < N do { l = Sku(names(i)) :: l; i += 1 }; sink = l; l.head.toString.length.toLong }),
      "list_sku_box" -> (() => { var l: List[SkuBox] = Nil; var i = 0; while i < N do { l = SkuBox(names(i)) :: l; i += 1 }; sink = l; l.head.value.length.toLong }))
    val measured = cases.map((name, f) => name -> perElement(f()))
    println("{\"probe\":\"allocation\",\"elements\":" + N + "," +
      "\"array_classes\":{\"opaque\":" + q(new Array[Cents](1).getClass.getSimpleName) +
      ",\"value_class\":" + q(new Array[CentsVal](1).getClass.getSimpleName) +
      ",\"sku\":" + q(new Array[Sku](1).getClass.getSimpleName) + "}," +
      measured.map((name, r) => q(name) + ":" + "%.2f".format(r._1)).mkString(",") + "}")
