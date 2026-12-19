import cats.effect.{IO, Ref}
import org.mockito.{ArgumentMatchers, Mockito}
import org.mockito.ArgumentMatchers.any
import shop.{Line, Order, OrderState}

// Служба оплаты заказа: списать деньги и сохранить заказ. Варианты: верный, рефакторинг (то же поведение через групповое сохранение), потерянное состояние, сохранение раньше списания.
trait Payments { def charge(id: Long, cents: Long): IO[Unit] }
trait Repo { def save(o: Order): IO[Unit]; def saveAll(os: List[Order]): IO[Unit] }

object Svc:
  val paid = (o: Order) => o.copy(state = OrderState.Paid)
  def correct(p: Payments, r: Repo)(o: Order): IO[Unit] = p.charge(o.id, o.totalCents) >> r.save(paid(o))
  def viaBulk(p: Payments, r: Repo)(o: Order): IO[Unit] = p.charge(o.id, o.totalCents) >> r.saveAll(List(paid(o)))
  def lostState(p: Payments, r: Repo)(o: Order): IO[Unit] = p.charge(o.id, o.totalCents) >> r.save(o)
  def saveFirst(p: Payments, r: Repo)(o: Order): IO[Unit] = r.save(paid(o)) >> p.charge(o.id, o.totalCents)

class DoublesSuite extends munit.CatsEffectSuite:
  val order = Order(7, "alice", List(Line("a", 1, 100)), OrderState.Reserved)
  type S = (Payments, Repo) => Order => IO[Unit]

  def stubbed = {
    val p = Mockito.mock(classOf[Payments]); val r = Mockito.mock(classOf[Repo])
    Mockito.when(p.charge(any(), any())).thenReturn(IO.unit)
    Mockito.when(r.save(any())).thenReturn(IO.unit)
    (p, r)
  }

  // Контракт мока: списание раньше сохранения, аргумент сохранения — any().
  def mockOrder(s: S): IO[Unit] = IO.defer {
    val (p, r) = stubbed
    s(p, r)(order).flatMap { _ => IO {
      val io = Mockito.inOrder(p, r)
      io.verify(p).charge(7L, 100L)
      io.verify(r).save(any())
    } }
  }

  // Тот же мок, но с проверкой значения: сохранён оплаченный заказ.
  def mockPaidArg(s: S): IO[Unit] = IO.defer {
    val (p, r) = stubbed
    s(p, r)(order).flatMap(_ => IO(Mockito.verify(r).save(ArgumentMatchers.argThat[Order](_.state == OrderState.Paid))).void)
  }

  // Фейк пишет журнал вызовов и хранит состояние: контракты проверяются раздельно.
  def fake(s: S): IO[(List[String], Option[OrderState], List[(Long, Long)])] =
    for
      log     <- Ref.of[IO, List[String]](Nil)
      charged <- Ref.of[IO, List[(Long, Long)]](Nil)
      saved   <- Ref.of[IO, Map[Long, Order]](Map.empty)
      p = new Payments { def charge(id: Long, c: Long) = log.update("charge" :: _) >> charged.update((id, c) :: _) }
      r = new Repo {
            def save(o: Order) = log.update("save" :: _) >> saved.update(_.updated(o.id, o))
            def saveAll(os: List[Order]) = log.update("save" :: _) >> saved.update(_ ++ os.map(o => o.id -> o))
          }
      _ <- s(p, r)(order)
      l <- log.get
      c <- charged.get
      m <- saved.get
    yield (l.reverse, m.get(7L).map(_.state), c)

  def fakeState(s: S): IO[Unit] = fake(s).map { (_, st, c) => assertEquals(c, List((7L, 100L))); assertEquals(st, Some(OrderState.Paid)) }
  def fakeOrder(s: S): IO[Unit] = fake(s).map((l, _, _) => assertEquals(l, List("charge", "save")))

  val variants = List[(String, S)]("correct" -> Svc.correct, "refactored" -> Svc.viaBulk, "lost-state" -> Svc.lostState, "save-first" -> Svc.saveFirst)
  variants.foreach { (n, s) =>
    test("mock-order-" + n)(mockOrder(s))
    test("mock-paid-arg-" + n)(mockPaidArg(s))
    test("fake-state-" + n)(fakeState(s))
    test("fake-order-" + n)(fakeOrder(s))
  }
  test("mock-unstubbed-npe") {
    IO.defer {
      val p = Mockito.mock(classOf[Payments]); val r = Mockito.mock(classOf[Repo])
      Svc.correct(p, r)(order)
    }
  }
