package shop.plain

import com.sun.net.httpserver.HttpServer
import java.net.InetSocketAddress
import java.nio.charset.StandardCharsets.UTF_8
import shop.{Orders, Sample}

// Тот же сервер, что у близнецов на Java и Kotlin: HttpServer из JDK, без библиотек.
object Main:
  def main(args: Array[String]): Unit =
    val port = sys.env.getOrElse("PORT", "8080").toInt
    val server = HttpServer.create(InetSocketAddress(port), 0)
    server.createContext("/orders/1", exchange => {
      val body = Orders.toJson(Sample.walk()).getBytes(UTF_8)
      exchange.getResponseHeaders.add("Content-Type", "application/json")
      exchange.sendResponseHeaders(200, body.length.toLong)
      exchange.getResponseBody.write(body)
      exchange.close()
    })
    server.start()
