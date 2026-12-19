import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.io.InputStream;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.Executors;
import java.util.concurrent.Semaphore;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Клиент стенда статьи 4: одни и те же запросы к любому из серверов.
 *
 *   wait <base>                               → дождаться готовности сервера
 *   contract <base>                           → строка JSON на каждый запрос контракта: статус, тип, тело
 *   stream <base> <path>                      → время до первого байта, полное время, байты, последняя строка
 *   load <base> <path> <concurrency> <requests> <runs> → прогрев до устойчивой пропускной способности, затем runs замеров
 *
 * Нагрузка: запросы идут с виртуальных потоков, одновременно не больше concurrency; каждый ответ сверяется
 * со статусом 200 и телом первого ответа байт в байт. Сам первый ответ печатается — скрипт стенда сверяет его
 * с ожидаемым заказом.
 */
public final class Client {
    static final HttpClient HTTP = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(Duration.ofSeconds(5)).executor(Executors.newVirtualThreadPerTaskExecutor()).build();

    static String json(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (char c : s.toCharArray()) {
            if (c == '"' || c == '\\') b.append('\\').append(c);
            else if (c < 0x20) b.append(String.format("\\u%04x", (int) c));
            else b.append(c);
        }
        return b.append('"').toString();
    }

    record Call(String name, String method, String path, String body) {}

    static final List<Call> CONTRACT = List.of(
            new Call("get_existing", "GET", "/orders/1", null),
            new Call("get_missing", "GET", "/orders/42", null),
            new Call("get_bad_id", "GET", "/orders/abc", null),
            new Call("post_valid", "POST", "/orders", "{\"customer\":\"bob\",\"lines\":[{\"sku\":\"sku-9\",\"qty\":3,\"priceCents\":250}]}"),
            new Call("post_malformed", "POST", "/orders", "{\"customer\":\"bob\",\"lines\":["),
            new Call("post_wrong_type", "POST", "/orders", "{\"customer\":\"bob\",\"lines\":\"none\"}"),
            new Call("post_invalid", "POST", "/orders", "{\"customer\":\"bob\",\"lines\":[]}"),
            new Call("delete_existing", "DELETE", "/orders/1", null),
            new Call("unknown_path", "GET", "/nope", null),
            new Call("pitfall_text", "GET", "/pitfall/text", null),
            new Call("events_bad_n", "GET", "/orders/1/events?n=abc", null),
            new Call("events_too_many", "GET", "/orders/1/events?n=999999999", null),
            new Call("events_overflow_n", "GET", "/orders/1/events?n=2147483648", null),
            new Call("post_trailing", "POST", "/orders", "{\"customer\":\"bob\",\"lines\":[{\"sku\":\"sku-9\",\"qty\":3,\"priceCents\":250}]} xyz"),
            new Call("duplicate_route", "GET", "/dup/1", null));

    static HttpResponse<byte[]> send(String base, Call c) throws Exception {
        HttpRequest.Builder b = HttpRequest.newBuilder(URI.create(base + c.path())).timeout(Duration.ofSeconds(10));
        HttpRequest.BodyPublisher body = c.body() == null ? HttpRequest.BodyPublishers.noBody() : HttpRequest.BodyPublishers.ofString(c.body());
        if (c.body() != null) b.header("Content-Type", "application/json");
        return HTTP.send(b.method(c.method(), body).build(), HttpResponse.BodyHandlers.ofByteArray());
    }

    static void contract(String base) throws Exception {
        for (Call c : CONTRACT) {
            HttpResponse<byte[]> r = send(base, c);
            String type = String.join("|", r.headers().allValues("content-type"));
            System.out.printf("{\"call\":\"%s\",\"status\":%d,\"content_type\":%s,\"body\":%s}%n",
                    c.name(), r.statusCode(), json(type), json(new String(r.body())));
        }
    }

    static void stream(String base, String path) throws Exception {
        HttpRequest req = HttpRequest.newBuilder(URI.create(base + path)).timeout(Duration.ofMinutes(2)).GET().build();
        long t0 = System.nanoTime();
        HttpResponse<InputStream> r = HTTP.send(req, HttpResponse.BodyHandlers.ofInputStream());
        long bytes = 0, firstNs = -1;
        byte[] buf = new byte[65536];
        java.security.MessageDigest got = java.security.MessageDigest.getInstance("SHA-256");
        byte[] tail = new byte[64];
        int tailLen = 0;
        try (InputStream in = r.body()) {
            int n;
            while ((n = in.read(buf)) > 0) {
                if (firstNs < 0) firstNs = System.nanoTime() - t0;
                bytes += n;
                got.update(buf, 0, n);
                int keep = Math.min(n, tail.length);
                System.arraycopy(buf, n - keep, tail, 0, keep);
                tailLen = keep;
            }
        }
        long totalNs = System.nanoTime() - t0;
        String last = new String(tail, 0, tailLen).trim();
        last = last.substring(last.lastIndexOf('\n') + 1);
        // Ожидаемое содержимое считается тем же порядком строк, потоково, без буферизации ответа.
        int lines = Integer.parseInt(path.substring(path.indexOf("n=") + 2));
        java.security.MessageDigest want = java.security.MessageDigest.getInstance("SHA-256");
        long wantBytes = 0;
        for (int i = 0; i < lines; i++) { byte[] l = ("event " + i + "\n").getBytes(); want.update(l); wantBytes += l.length; }
        boolean exact = java.util.Arrays.equals(got.digest(), want.digest()) && wantBytes == bytes;
        System.out.printf("{\"status\":%d,\"chunked\":%b,\"ttfb_ms\":%.1f,\"total_ms\":%.1f,\"bytes\":%d,\"expected_bytes\":%d,\"sha256_match\":%b,\"last_line\":%s}%n",
                r.statusCode(), r.headers().firstValue("transfer-encoding").map(v -> v.contains("chunked")).orElse(false),
                firstNs / 1e6, totalNs / 1e6, bytes, wantBytes, exact, json(last));
    }

    record Run(double rps, double p50ms, double p99ms, int bad) {}

    static Run burst(String base, String path, int concurrency, int requests, byte[] expected) throws Exception {
        Semaphore permits = new Semaphore(concurrency);
        long[] lat = new long[requests];
        AtomicInteger bad = new AtomicInteger();
        HttpRequest req = HttpRequest.newBuilder(URI.create(base + path)).timeout(Duration.ofSeconds(30)).GET().build();
        long t0 = System.nanoTime();
        try (var pool = Executors.newVirtualThreadPerTaskExecutor()) {
            for (int i = 0; i < requests; i++) {
                permits.acquire();
                final int k = i;
                pool.submit(() -> {
                    long s = System.nanoTime();
                    try {
                        HttpResponse<byte[]> r = HTTP.send(req, HttpResponse.BodyHandlers.ofByteArray());
                        if (r.statusCode() != 200 || !Arrays.equals(expected, r.body())) bad.incrementAndGet();
                    } catch (Exception e) {
                        bad.incrementAndGet();
                    } finally {
                        lat[k] = System.nanoTime() - s;
                        permits.release();
                    }
                });
            }
        }
        long total = System.nanoTime() - t0;
        Arrays.sort(lat);
        return new Run(requests / (total / 1e9), lat[requests / 2] / 1e6, lat[(int) (requests * 0.99)] / 1e6, bad.get());
    }

    static void load(String base, String path, int concurrency, int requests, int runs) throws Exception {
        HttpResponse<byte[]> first = HTTP.send(HttpRequest.newBuilder(URI.create(base + path)).GET().build(), HttpResponse.BodyHandlers.ofByteArray());
        byte[] expected = first.body();
        // Прогрев: пока медиана пропускной способности последних трёх не отойдёт от предыдущих трёх меньше чем на 5%,
        // но не меньше двадцати серий и не больше шестидесяти.
        List<Double> warm = new ArrayList<>();
        String stop = "max_runs";
        while (warm.size() < 60) {
            warm.add(burst(base, path, concurrency, requests, expected).rps());
            int n = warm.size();
            if (n >= 20) {
                double last = median(warm.subList(n - 3, n)), prev = median(warm.subList(n - 6, n - 3));
                if (Math.abs(last - prev) <= 0.05 * prev) { stop = "stable"; break; }
            }
        }
        List<Run> measured = new ArrayList<>();
        for (int i = 0; i < runs; i++) measured.add(burst(base, path, concurrency, requests, expected));
        System.out.printf("{\"first_status\":%d,\"first_body\":%s,\"body_bytes\":%d,\"warmup\":%d,\"stop\":\"%s\",\"rps\":%.0f,\"p50_ms\":%.2f,\"p99_ms\":%.2f,\"bad\":%d}%n",
                first.statusCode(), json(new String(expected)), expected.length, warm.size(), stop,
                median(measured.stream().map(Run::rps).toList()), median(measured.stream().map(Run::p50ms).toList()),
                median(measured.stream().map(Run::p99ms).toList()), measured.stream().mapToInt(Run::bad).sum());
    }

    static double median(List<Double> xs) {
        List<Double> s = new ArrayList<>(xs);
        s.sort(null);
        return s.get(s.size() / 2);
    }

    // Ждать, пока сервер ответит 200 на заказ №1, — не дольше 60 секунд.
    static void waitReady(String base) throws Exception {
        long until = System.nanoTime() + 60_000_000_000L;
        while (System.nanoTime() < until) {
            try {
                if (send(base, CONTRACT.get(0)).statusCode() == 200) { System.out.println("{\"ready\":true}"); return; }
            } catch (Exception e) { Thread.sleep(200); }
        }
        throw new IllegalStateException("сервер не ответил за 60 с");
    }

    public static void main(String[] a) throws Exception {
        switch (a[0]) {
            case "wait" -> waitReady(a[1]);
            case "contract" -> contract(a[1]);
            case "stream" -> stream(a[1], a[2]);
            case "load" -> load(a[1], a[2], Integer.parseInt(a[3]), Integer.parseInt(a[4]), Integer.parseInt(a[5]));
            default -> throw new IllegalArgumentException(a[0]);
        }
    }
}
