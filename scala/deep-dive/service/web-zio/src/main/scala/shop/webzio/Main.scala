package shop.webzio

import shop.{Line, Order, OrderState, Orders, Sample}
import zio.*
import zio.http.*
import zio.json.*
import zio.stream.{ZPipeline, ZStream}

// API заказов на ZIO-HTTP: маршрут — значение с типизированным шаблоном пути.
object Main extends ZIOAppDefault:
  final case class NewOrder(customer: String, lines: List[Line])
  final case class View(id: Long, customer: String, state: String, totalCents: Long, lines: List[Line])

  given JsonCodec[Line] = DeriveJsonCodec.gen
  given JsonCodec[NewOrder] = DeriveJsonCodec.gen
  given JsonCodec[View] = DeriveJsonCodec.gen

  def view(o: Order): View = View(o.id, o.customer, o.state.toString, o.totalCents, o.lines)
  def error(status: Status, message: String): Response =
    Response.json(Map("error" -> message).toJson).status(status)

  // Нечисловой n молча становится значением по умолчанию — так здесь написано; http4s в том же случае отвечает 404.
  def count(req: Request): Int = req.url.queryParams.getAll("n").headOption.flatMap(_.toIntOption).getOrElse(10)
  // Предел n: маршруты событий — стендовые, без предела «тело из памяти» займёт сколько попросят.
  val MaxLines = 5_000_000

  def routes(store: Ref[Map[Long, Order]]): Routes[Any, Response] = Routes(
    // Пара к маршруту-ловушке http4s: здесь строка уходит текстом.
    Method.GET / "pitfall" / "text" -> handler(Response.text("hello")),
    // Повтор: два обработчика на один путь и метод — компилятор молчит, отвечает какой-то один.
    Method.GET / "dup" / long("x") -> handler { (_: Long, _: Request) => Response.text("first") },
    Method.GET / "dup" / long("x") -> handler { (_: Long, _: Request) => Response.text("second") },
    Method.GET / "orders" / long("id") -> handler { (id: Long, _: Request) =>
      store.get.map(_.get(id) match
        case Some(o) => Response.json(view(o).toJson)
        case None    => error(Status.NotFound, "order not found"))
    },
    Method.POST / "orders" -> handler { (req: Request) =>
      req.body.asString.orDie.flatMap { raw =>
        raw.fromJson[NewOrder] match
          case Left(_) => ZIO.succeed(error(Status.BadRequest, "malformed json"))
          case Right(n) =>
            Orders.validate(Order(0, n.customer, n.lines, OrderState.Created)) match
              case Left(r) => ZIO.succeed(error(Status.UnprocessableEntity, Orders.describe(r)))
              case Right(o) =>
                store.modify { m =>
                  val created = o.copy(id = m.keys.max + 1)
                  (created, m.updated(created.id, created))
                }.map(created => Response.json(view(created).toJson).status(Status.Created))
      }
    },
    // Тело — поток: строки порождаются по мере отправки.
    Method.GET / "orders" / long("id") / "events" -> handler { (_: Long, req: Request) =>
      if count(req) > MaxLines then error(Status.BadRequest, s"n must be at most $MaxLines") else Response(
        status = Status.Ok,
        headers = Headers(Header.ContentType(MediaType.text.plain)),
        body = Body.fromStreamChunked(ZStream.range(0, count(req)).map(i => s"event $i\n").via(ZPipeline.utf8Encode)))
    },
    // Тот же ответ, собранный в памяти целиком до отправки.
    Method.GET / "orders" / long("id") / "events-buffered" -> handler { (_: Long, req: Request) =>
      if count(req) > MaxLines then ZIO.succeed(error(Status.BadRequest, s"n must be at most $MaxLines")) else ZIO.succeed(Iterator.range(0, count(req)).map(i => s"event $i\n").mkString).map(body =>
        Response(status = Status.Ok, headers = Headers(Header.ContentType(MediaType.text.plain)), body = Body.fromString(body)))
    },
  )

  def run =
    Ref.make(Map(Sample.order.id -> Sample.order)).flatMap { store =>
      Server.serve(routes(store)).provide(Server.defaultWithPort(sys.env.getOrElse("PORT", "8080").toInt))
    }
