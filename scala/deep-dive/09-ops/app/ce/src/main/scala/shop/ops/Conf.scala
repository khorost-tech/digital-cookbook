package shop.ops

import cats.effect.{ExitCode, IO, IOApp}
import cats.syntax.all.*
import ciris.*

// Конфигурация: ciris читает все значения и накапливает все ошибки; наивный вариант падает на первой же.
object Conf extends IOApp:
  final case class App(port: Int, dbUrl: String, token: Secret[String])

  val typed: ConfigValue[IO, App] =
    (env("PORT").as[Int], env("DB_URL"), env("API_TOKEN").secret).parMapN(App.apply)

  def run(args: List[String]): IO[ExitCode] = args.head match
    case "typed" =>
      typed.attempt[IO].flatMap {
        case Right(c) => IO.println(ujson("ok" -> "true", "rendered" -> quote(c.toString))).as(ExitCode.Success)
        case Left(e)  => IO.println(ujson("ok" -> "false", "messages" -> e.messages.toList.map(quote).mkString("[", ",", "]"))).as(ExitCode(1))
      }
    case "naive" =>
      IO {
        val port = sys.env("PORT").toInt
        val db = sys.env("DB_URL")
        val token = sys.env("API_TOKEN")
        (port, db, token)
      }.attempt.flatMap {
        case Right(_) => IO.println(ujson("ok" -> "true")).as(ExitCode.Success)
        case Left(e)  => IO.println(ujson("ok" -> "false", "error" -> quote(e.toString))).as(ExitCode(1))
      }

  def quote(s: String): String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", " ") + "\""
  def ujson(kv: (String, String)*): String = kv.map((k, v) => s"\"$k\":$v").mkString("{", ",", "}")
