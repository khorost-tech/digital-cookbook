package shop.webce

import cats.effect.{IO, IOApp, Ref}
import cats.syntax.semigroupk.*
import com.comcast.ip4s.{Port, ipv4, port}
import fs2.{Stream, text}
import io.circe.{Codec, Encoder, Json}
import io.circe.generic.semiauto.deriveCodec
import io.circe.syntax.*
import org.http4s.{EntityDecoder, EntityEncoder, HttpRoutes, MediaType}
import org.http4s.circe.{jsonEncoder, jsonOf}
import org.http4s.dsl.io.*
import org.http4s.ember.server.EmberServerBuilder
import org.http4s.headers.`Content-Type`
import org.typelevel.log4cats.LoggerFactory
import org.typelevel.log4cats.noop.NoOpFactory
import shop.{Line, Order, OrderState, Orders, Sample}

// API заказов на http4s: маршрут — частичная функция из запроса в IO ответа.
object Main extends IOApp.Simple:
  given LoggerFactory[IO] = NoOpFactory[IO]

  final case class NewOrder(customer: String, lines: List[Line])
  final case class View(id: Long, customer: String, state: String, totalCents: Long, lines: List[Line])

  given Codec[Line] = deriveCodec
  given Codec[NewOrder] = deriveCodec
  given Codec[View] = deriveCodec
  // Кодеки JSON — точечно, для своих типов. Глобальный импорт CirceEntityCodec.* превращает в JSON и строки:
  // Ok("текст") уходит как "\"текст\"" — это показывает маршрут /pitfall/text в Pitfall.scala.
  given EntityDecoder[IO, NewOrder] = jsonOf[IO, NewOrder]

  def view(o: Order): View = View(o.id, o.customer, o.state.toString, o.totalCents, o.lines)
  def error(message: String): Json = Json.obj("error" -> Json.fromString(message))

  object Count extends OptionalQueryParamDecoderMatcher[Int]("n")
  // Предел n: маршруты событий — стендовые, без предела «тело из памяти» займёт сколько попросят.
  val MaxLines = 5_000_000
  def tooMany(n: Option[Int]): Boolean = n.exists(_ > MaxLines)

  def routes(store: Ref[IO, Map[Long, Order]]): HttpRoutes[IO] = Pitfall.routes <+> Shadow.routes <+> HttpRoutes.of[IO] {
    case GET -> Root / "orders" / LongVar(id) =>
      store.get.map(_.get(id)).flatMap {
        case Some(o) => Ok(view(o).asJson)
        case None    => NotFound(error("order not found"))
      }

    case req @ POST -> Root / "orders" =>
      req.attemptAs[NewOrder].value.flatMap {
        case Left(_) => BadRequest(error("malformed json"))
        case Right(n) =>
          Orders.validate(Order(0, n.customer, n.lines, OrderState.Created)) match
            case Left(r) => UnprocessableContent(error(Orders.describe(r)))
            case Right(o) =>
              store.modify { m =>
                val created = o.copy(id = m.keys.max + 1)
                (m.updated(created.id, created), created)
              }.flatMap(created => Created(view(created).asJson))
      }

    // Тело — поток: строки порождаются по мере отправки, кусками по 4096 строк (как ZStream.range по умолчанию).
    case GET -> Root / "orders" / LongVar(_) / ("events" | "events-per-element" | "events-buffered") :? Count(n) if tooMany(n) =>
      BadRequest(error(s"n must be at most $MaxLines"))

    case GET -> Root / "orders" / LongVar(_) / "events" :? Count(n) =>
      Ok(Stream.range(0, n.getOrElse(10)).chunkN(4096).map(_.map(i => s"event $i\n").toList.mkString)
          .through(text.utf8.encode).covary[IO], `Content-Type`(MediaType.text.plain))

    // Тот же поток поэлементно: каждая строка — отдельный элемент потока.
    case GET -> Root / "orders" / LongVar(_) / "events-per-element" :? Count(n) =>
      Ok(Stream.range(0, n.getOrElse(10)).map(i => s"event $i\n").through(text.utf8.encode).covary[IO],
        `Content-Type`(MediaType.text.plain))

    // Тот же ответ, собранный в памяти целиком до отправки.
    case GET -> Root / "orders" / LongVar(_) / "events-buffered" :? Count(n) =>
      IO(Iterator.range(0, n.getOrElse(10)).map(i => s"event $i\n").mkString).flatMap(body =>
        Ok(body, `Content-Type`(MediaType.text.plain)))
  }

  def run: IO[Unit] =
    val p = sys.env.get("PORT").flatMap(Port.fromString).getOrElse(port"8080")
    Ref.of[IO, Map[Long, Order]](Map(Sample.order.id -> Sample.order)).flatMap { store =>
      EmberServerBuilder.default[IO].withHost(ipv4"0.0.0.0").withPort(p).withHttpApp(routes(store).orNotFound)
        .build.useForever
    }
