package shop.conflict

import io.getquill.*
import io.getquill.jdbczio.Quill
import zio.*
import zio.http.{Body, Header, MediaType, Request, RoutePattern, Routes, URL}
import zio.http.endpoint.Endpoint
import zio.json.{DeriveJsonDecoder, DeriveJsonEncoder, JsonDecoder, JsonEncoder}
import zio.schema.{DeriveSchema, Schema}

// В одном процессе — оба пути, где участвует zio-json: Quill пишет и читает jsonb через кодеки zio-json
// (Quill собран с 0.7.1), ZIO-HTTP разбирает и пишет JSON тела через zio-schema-json. На classpath — zio-json 1.0.0.
final case class Payload(note: String, tags: List[String])
object Payload:
  given JsonEncoder[Payload] = DeriveJsonEncoder.gen
  given JsonDecoder[Payload] = DeriveJsonDecoder.gen
  given Schema[Payload] = DeriveSchema.gen

final case class Docs(id: Long, payload: JsonbValue[Payload])

object Main extends ZIOAppDefault:
  val url = sys.env.getOrElse("DB_URL", "jdbc:postgresql://localhost:5432/shop")

  val dataSource = ZLayer.scoped(ZIO.fromAutoCloseable(ZIO.attempt {
    val c = com.zaxxer.hikari.HikariConfig()
    c.setJdbcUrl(url); c.setUsername("postgres"); c.setPassword("postgres")
    com.zaxxer.hikari.HikariDataSource(c)
  }))

  val jsonb = ZIO.serviceWithZIO[Quill.Postgres[SnakeCase]] { quill =>
    import quill.*
    val doc = Docs(1, JsonbValue(Payload("hello", List("a", "b"))))
    for
      _    <- quill.run(query[Docs].insertValue(lift(doc)))
      back <- quill.run(query[Docs].filter(_.id == 1L))
    yield back
  }

  // HTTP-эндпоинт с JSON на входе и выходе: тело разбирает и пишет ZIO-HTTP, вызов — в процессе, без сервера.
  val echo = Endpoint(RoutePattern.POST / "echo").in[Payload].out[Payload]
  val routes = Routes(echo.implement((p: Payload) => ZIO.succeed(p.copy(note = p.note + "!"))))

  val http = ZIO.scoped {
    for
      url  <- ZIO.succeed(URL.decode("/echo").toOption.get)
      req   = Request.post(url, Body.fromString("""{"note":"hi","tags":["x"]}""")).addHeader(Header.ContentType(MediaType.application.json))
      resp <- routes.runZIO(req)
      body <- resp.body.asString
    yield (resp.status.code, body)
  }

  def esc(s: String): String = s.replace("\\", "\\\\").replace("\"", "\\\"").take(300).mkString("\"", "", "\"")

  def run =
    for
      j <- jsonb.provide(dataSource, Quill.Postgres.fromNamingStrategy(SnakeCase)).exit
      h <- http.exit
      (jok, jdetail) = j match
        case Exit.Success(rows) => (rows.map(_.payload.value) == List(Payload("hello", List("a", "b"))), rows.mkString)
        case Exit.Failure(c)    => (false, c.squash.getClass.getName + ": " + Option(c.squash.getMessage).getOrElse(""))
      (hok, hstatus, hbody) = h match
        case Exit.Success((code, body)) => (code == 200 && body.fromJsonOpt.contains(Payload("hi!", List("x"))), code, body)
        case Exit.Failure(c)            => (false, 0, c.squash.getClass.getName + ": " + Option(c.squash.getMessage).getOrElse(""))
      _ <- Console.printLine(s"""{"probe":"conflict_jsonb","roundtrip_ok":$jok,"detail":${esc(jdetail)},""" +
                             s""""http_ok":$hok,"http_status":$hstatus,"http_body":${esc(hbody)}}""")
    yield ()

  extension (s: String) def fromJsonOpt: Option[Payload] = summon[JsonDecoder[Payload]].decodeJson(s).toOption
