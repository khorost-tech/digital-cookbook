import org.scalacheck.{Gen, Prop, Test}
import org.scalacheck.rng.Seed
import shop.{Line, Rejection, Stock}

// Свойства: запас не уходит в минус. Вариант с ошибкой проверяет каждую строку против исходного остатка и не видит повторов SKU.
object Bugged:
  def reserve(s: Stock, lines: List[Line]): Either[Rejection, Stock] =
    lines.find(l => s.available.getOrElse(l.sku, 0) < l.qty) match
      case Some(l) => Left(Rejection.OutOfStock(l.sku, l.qty, s.available.getOrElse(l.sku, 0)))
      case None    => Right(Stock(lines.foldLeft(s.available)((m, l) => m.updated(l.sku, m.getOrElse(l.sku, 0) - l.qty))))

class PropsSuite extends munit.FunSuite:
  val start = Stock(Map("a" -> 5, "b" -> 5))
  val line = for { sku <- Gen.oneOf("a", "b"); qty <- Gen.choose(1, 5) } yield Line(sku, qty, 100)
  val lines = Gen.listOf(line)
  val params = Test.Parameters.default.withMinSuccessfulTests(2000).withInitialSeed(Seed(42L))
  def nonNegative(f: List[Line] => Either[Rejection, Stock])(ls: List[Line]): Boolean =
    f(ls).fold(_ => true, _.available.values.forall(_ >= 0))

  // Заказ, который запас заведомо покрывает: запас — сумма строк по SKU плюс добавка.
  val covered = for { ls <- lines; extra <- Gen.choose(0, 3) } yield
    val totals = ls.groupMapReduce(_.sku)(_.qty)(_ + _)
    (ls, totals, Stock(totals.map((k, v) => k -> (v + extra))), extra)
  def accepted(f: (Stock, List[Line]) => Either[Rejection, Stock]) = Prop.forAll(covered) { (ls, totals, s, extra) =>
    f(s, ls).exists(r => totals.forall((k, _) => r.available(k) == extra))
  }

  test("example-passes-on-bugged") { assert(nonNegative(Bugged.reserve(start, _))(List(Line("a", 2, 100)))) }

  def report(name: String, r: Test.Result): Unit = r.status match
    case Test.Failed(args, _) => println(s"""{"prop":"$name","status":"failed","succeeded":${r.succeeded},"shrunk":"${args.map(_.arg).mkString(";")}","orig":"${args.map(_.origArg).mkString(";")}","shrinks":${args.map(_.shrinks).sum}}""")
    case s => println(s"""{"prop":"$name","status":"${s.getClass.getSimpleName.toLowerCase}","succeeded":${r.succeeded},"discarded":${r.discarded}}""")

  test("report") {
    report("correct", Test.check(params, Prop.forAll(lines)(nonNegative(start.reserve))))
    report("correct_accepted", Test.check(params, accepted((s, ls) => s.reserve(ls))))
    report("always_left_non_negative", Test.check(params, Prop.forAll(lines)(nonNegative(_ => Left(Rejection.Invalid("no"))))))
    report("always_left_accepted", Test.check(params, accepted((_, _) => Left(Rejection.Invalid("no")))))
    report("bugged", Test.check(params, Prop.forAll(lines)(nonNegative(Bugged.reserve(start, _)))))
    report("bugged_same_seed", Test.check(params, Prop.forAll(lines)(nonNegative(Bugged.reserve(start, _)))))
    val even = Gen.choose(1, 50).map(_ * 2)
    report("even_shrink", Test.check(params, Prop.forAll(even)(x => x % 2 == 0 && x < 20)))
    report("even_no_shrink", Test.check(params, Prop.forAllNoShrink(even)(x => x % 2 == 0 && x < 20)))
    report("discarded", Test.check(params, Prop.forAll(Gen.choose(1, 1000).suchThat(_ % 997 == 0))(_ > 0)))
  }
