package shop

import com.sun.net.httpserver.HttpServer
import java.net.InetSocketAddress

// Тот же сервер, что у Scala-варианта plain: HttpServer из JDK, без библиотек.
fun main() {
    val port = (System.getenv("PORT") ?: "8080").toInt()
    val server = HttpServer.create(InetSocketAddress(port), 0)
    server.createContext("/orders/1") { exchange ->
        val body = Orders.toJson(Sample.walk()).toByteArray()
        exchange.responseHeaders.add("Content-Type", "application/json")
        exchange.sendResponseHeaders(200, body.size.toLong())
        exchange.responseBody.write(body)
        exchange.close()
    }
    server.start()
}
