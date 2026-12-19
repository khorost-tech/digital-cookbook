package shop.opsz

import zio.*

// Конфигурация на ZIO: Config в ядре, чтение из окружения; Config.Secret не печатает значение.
object Conf extends ZIOAppDefault:
  final case class App(port: Int, dbUrl: String, token: Config.Secret)
  val cfg: Config[App] = (Config.int("PORT") ++ Config.string("DB_URL") ++ Config.secret("API_TOKEN")).map(App.apply)
  def quote(s: String) = "\"" + s.replace("\\", "\\\\").replace("\"", "'").replace("\n", " ") + "\""

  def run = ZIO.withConfigProvider(ConfigProvider.envProvider) {
    ZIO.config(cfg).either.flatMap {
      case Right(c) => Console.printLine(s"""{"ok":true,"rendered":${quote(c.toString)}}""")
      case Left(e)  => Console.printLine(s"""{"ok":false,"message":${quote(e.getMessage)}}""") *> exit(ExitCode.failure)
    }
  }
