import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;

/**
 * HTTP-клиент стенда статьи 9.
 *   wait <url>                  — ждать ответа сервера (30 с)
 *   get <url>                   — ответ одной строкой JSON: статус, тело, время; обрыв соединения — status 0
 *   abort <хост> <порт> <путь> <мс> — отправить GET по HTTP/1.1 и закрыть сокет через заданное время; печатает отметку перед close()
 */
public final class Probe {
    static final HttpClient HTTP = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(Duration.ofSeconds(2)).build();

    static HttpRequest req(String url) {
        return HttpRequest.newBuilder(URI.create(url)).timeout(Duration.ofSeconds(30)).GET().build();
    }

    public static void main(String[] a) throws Exception {
        switch (a[0]) {
            case "wait" -> {
                long t0 = System.nanoTime();
                while (true) {
                    try {
                        HTTP.send(req(a[1]), HttpResponse.BodyHandlers.discarding());
                        return;
                    } catch (java.io.IOException e) {
                        if (System.nanoTime() - t0 > 30_000_000_000L) throw e;
                        Thread.sleep(20);
                    }
                }
            }
            case "get" -> {
                long t0 = System.nanoTime();
                int status = 0;
                String body = "";
                try {
                    HttpResponse<String> r = HTTP.send(req(a[1]), HttpResponse.BodyHandlers.ofString());
                    status = r.statusCode();
                    body = r.body();
                } catch (java.io.IOException e) {
                    status = 0;
                }
                System.out.printf("{\"status\":%d,\"body\":\"%s\",\"ms\":%d}%n", status, body, (System.nanoTime() - t0) / 1_000_000);
            }
            case "abort" -> {
                long closeStart;
                try (Socket s = new Socket()) {
                    s.connect(new InetSocketAddress(a[1], Integer.parseInt(a[2])), 2000);
                    OutputStream o = s.getOutputStream();
                    o.write(("GET " + a[3] + " HTTP/1.1\r\nHost: x\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
                    o.flush();
                    Thread.sleep(Long.parseLong(a[4]));
                    closeStart = System.currentTimeMillis();      // отметка строго до close(): сервер может заметить разрыв раньше, чем клиент допишет следующую строку
                }
                System.out.printf("{\"close_start_ms\":%d}%n", closeStart);
            }
            default -> throw new IllegalArgumentException(a[0]);
        }
    }
}
