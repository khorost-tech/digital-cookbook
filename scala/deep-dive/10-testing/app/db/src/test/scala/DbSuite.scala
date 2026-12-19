import cats.effect.{IO, Resource}
import com.dimafeng.testcontainers.PostgreSQLContainer
import doobie.*
import doobie.implicits.*
import doobie.munit.analysisspec.IOChecker
import org.testcontainers.utility.DockerImageName

// Настоящий Postgres: контейнер на набор, analysis запросов Doobie, изоляция тестов откатом транзакции.
class DbSuite extends _root_.munit.CatsEffectSuite with IOChecker:
  override def munitTimeout = scala.concurrent.duration.Duration(120, "s")

  // Контейнер и схема — на весь набор; munit-cats-effect откроет фикстуру до первого теста.
  val pg = ResourceSuiteLocalFixture("pg", Resource.make(IO.blocking {
    val t0 = System.nanoTime
    val c = PostgreSQLContainer.Def(DockerImageName.parse(sys.env("PG_IMAGE")).asCompatibleSubstituteFor("postgres")).start()
    java.nio.file.Files.createDirectories(java.nio.file.Path.of("target/stamps"))
    java.nio.file.Files.writeString(java.nio.file.Path.of("target/stamps/pg_start_ms.txt"), ((System.nanoTime - t0) / 1000000).toString)
    c
  })(c => IO.blocking(c.stop())).evalTap { c =>
    sql"create table orders(id bigint primary key, customer text not null, total_cents bigint not null)".update.run
      .transact(Transactor.fromDriverManager[IO]("org.postgresql.Driver", c.jdbcUrl, c.username, c.password, None))
  })
  override def munitFixtures = List(pg)

  lazy val xa = Transactor.fromDriverManager[IO]("org.postgresql.Driver", pg().jdbcUrl, pg().username, pg().password, None)
  override def transactor = xa
  // Transactor, откатывающий транзакцию после каждого теста.
  lazy val rollback = Transactor.after.set(xa, doobie.HC.rollback)

  val good = sql"select id, customer, total_cents from orders where id = ${1L}".query[(Long, String, Long)]
  val wrongType = sql"select id, customer from orders where id = ${1L}".query[(Long, Int)]
  val nullable = sql"select id, customer from orders where id = ${1L}".query[(Long, Option[String])]
  val wrongColumn = sql"select id, cusomer from orders where id = ${1L}".query[(Long, String)]

  test("analysis-good")(check(good))
  test("analysis-wrong-type-red")(check(wrongType))
  test("analysis-wrong-column-red")(check(wrongColumn))
  test("analysis-nullable-warns-only")(check(nullable))

  def insert(id: Long): ConnectionIO[Int] = sql"insert into orders values ($id, 'a', 1)".update.run
  def count(id: Long): IO[Int] = sql"select count(*) from orders where id = $id".query[Int].unique.transact(xa)

  // Сценарии независимы от порядка: у каждого свой id.
  test("rollback-leaves-no-row") {
    for
      a <- insert(200).transact(rollback)
      b <- insert(200).transact(rollback)
      n <- count(200)
    yield assertEquals((a, b, n), (1, 1, 0))
  }
  test("no-rollback-collides-23505") {
    for
      a <- insert(300).transact(xa)
      b <- insert(300).transact(xa).attemptSql
      n <- count(300)
    yield assertEquals((a, b.left.map(_.getSQLState).map(_ => ()), n), (1, Left("23505"), 1))
  }
