import java.io.File;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeUnit;

/**
 * Старт вариантов сервиса: от запуска процесса до первого верного ответа на GET /orders/1, память, серия запросов.
 *
 *   java Startup run <раундов> <запросов> <имя|эталон|команда>...  — замер; порядок вариантов — ABBA по раундам
 *   java Startup train <запросов> <команда>                        — обучающий прогон: старт, запросы, SIGTERM
 *   java Startup once <эталон> <файл stderr> <команда>             — один запуск: ответ или код выхода, stderr в файл
 *   java Startup check <url> <эталон>                              — ждать ответа уже запущенного сервера (30 с)
 *   java Startup reject <url> <сообщение>                          — POST заказа без строк: ждём 422 и {"error":"сообщение"}
 *
 * Эталон — walked (заказ после резерва, оплаты, отгрузки: модуль plain) или created (исходный заказ: http4s, ZIO-HTTP).
 * Ответ проверяется строго: статус 200, единственный Content-Type, равный application/json (имя заголовка — без
 * учёта регистра), тело байт в байт. Команда — строка, разбитая по пробелам; процессу задаётся PORT.
 */
public final class Startup {
    static final String LINES = "\"lines\":[{\"sku\":\"sku-1\",\"qty\":2,\"priceCents\":1500},{\"sku\":\"sku-2\",\"qty\":1,\"priceCents\":4200}]}";
    static final String WALKED = "{\"id\":1,\"customer\":\"alice\",\"state\":\"Shipped\",\"totalCents\":7200," + LINES;
    static final String CREATED = "{\"id\":1,\"customer\":\"alice\",\"state\":\"Created\",\"totalCents\":7200," + LINES;
    static final HttpClient CLIENT = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(Duration.ofMillis(200)).build();

    record Variant(String name, byte[] expected, List<String> cmd) {}

    static byte[] expected(String key) {
        return switch (key) {
            case "walked" -> WALKED.getBytes(StandardCharsets.UTF_8);
            case "created" -> CREATED.getBytes(StandardCharsets.UTF_8);
            default -> throw new IllegalArgumentException("эталон " + key);
        };
    }

    static boolean valid(HttpResponse<byte[]> r, byte[] expected) {
        return r.statusCode() == 200 && r.headers().allValues("content-type").equals(List.of("application/json"))
                && Arrays.equals(expected, r.body());
    }

    static HttpResponse<byte[]> get(URI uri) throws IOException, InterruptedException {
        return CLIENT.send(HttpRequest.newBuilder(uri).timeout(Duration.ofSeconds(5)).GET().build(),
                HttpResponse.BodyHandlers.ofByteArray());
    }

    static long rssKb(long pid) throws IOException {
        for (String line : Files.readAllLines(Path.of("/proc/" + pid + "/status")))
            if (line.startsWith("VmRSS:")) return Long.parseLong(line.replaceAll("\\D", ""));
        throw new IllegalStateException("нет VmRSS");
    }

    static Process start(List<String> cmd, int port, ProcessBuilder.Redirect err) throws IOException {
        ProcessBuilder pb = new ProcessBuilder(cmd).redirectOutput(ProcessBuilder.Redirect.DISCARD).redirectError(err);
        pb.environment().put("PORT", Integer.toString(port));
        return pb.start();
    }

    /** Первый ответ, или null, если процесс завершился раньше; 30 с без ответа — ошибка пробы. */
    static HttpResponse<byte[]> first(Process p, URI uri, long t0, String name) throws Exception {
        while (true) {
            if (p != null && !p.isAlive()) return null;
            if (System.nanoTime() - t0 > 30_000_000_000L) throw new IllegalStateException(name + ": нет ответа 30 с");
            try {
                return get(uri);
            } catch (IOException e) {
                Thread.sleep(2);
            }
        }
    }

    static void stop(Process p) throws InterruptedException {
        p.destroy();   // SIGTERM: JVM завершается штатно и успевает записать AOT-кеш
        if (!p.waitFor(60, TimeUnit.SECONDS)) p.destroyForcibly().waitFor();
    }

    static String run(Variant v, int round, int position, int load, int port) throws Exception {
        URI uri = URI.create("http://127.0.0.1:" + port + "/orders/1");
        long t0 = System.nanoTime();
        Process p = start(v.cmd(), port, ProcessBuilder.Redirect.DISCARD);
        try {
            HttpResponse<byte[]> r = first(p, uri, t0, v.name());
            if (r == null) throw new IllegalStateException(v.name() + ": процесс завершился, код " + p.exitValue());
            long firstNs = System.nanoTime() - t0;
            boolean firstValid = valid(r, v.expected());
            long rssFirst = rssKb(p.pid());
            int bad = 0;
            long l0 = System.nanoTime();
            for (int i = 0; i < load; i++) if (!valid(get(uri), v.expected())) bad++;
            long loadNs = System.nanoTime() - l0;
            return String.format("{\"variant\":\"%s\",\"round\":%d,\"position\":%d,\"first_valid\":%b,\"first_ms\":%.1f,"
                            + "\"rss_first_kb\":%d,\"load\":%d,\"bad\":%d,\"load_ms\":%.1f,\"rss_load_kb\":%d}",
                    v.name(), round, position, firstValid, firstNs / 1e6, rssFirst, load, bad, loadNs / 1e6, rssKb(p.pid()));
        } finally {
            stop(p);
        }
    }

    public static void main(String[] argv) throws Exception {
        switch (argv[0]) {
            case "train" -> {
                int load = Integer.parseInt(argv[1]);
                Process p = start(List.of(argv[2].split(" ")), 18000, ProcessBuilder.Redirect.DISCARD);
                URI uri = URI.create("http://127.0.0.1:18000/orders/1");
                if (first(p, uri, System.nanoTime(), "train") == null) throw new IllegalStateException("train: процесс завершился");
                for (int i = 0; i < load; i++) get(uri);
                stop(p);
                System.out.printf("{\"train\":true,\"requests\":%d,\"exit\":%d}%n", load, p.exitValue());
            }
            case "once" -> {
                Process p = start(List.of(argv[3].split(" ")), 18001, ProcessBuilder.Redirect.to(new File(argv[2])));
                try {
                    HttpResponse<byte[]> r = first(p, URI.create("http://127.0.0.1:18001/orders/1"), System.nanoTime(), "once");
                    if (r == null) System.out.printf("{\"served\":false,\"exit\":%d}%n", p.exitValue());
                    else System.out.printf("{\"served\":true,\"valid\":%b}%n", valid(r, expected(argv[1])));
                } finally {
                    if (p.isAlive()) stop(p);
                }
            }
            case "check" -> {
                HttpResponse<byte[]> r = first(null, URI.create(argv[1]), System.nanoTime(), "check");
                System.out.printf("{\"valid\":%b,\"status\":%d}%n", valid(r, expected(argv[2])), r.statusCode());
            }
            case "reject" -> {
                HttpRequest post = HttpRequest.newBuilder(URI.create(argv[1])).timeout(Duration.ofSeconds(5))
                        .header("Content-Type", "application/json")
                        .POST(HttpRequest.BodyPublishers.ofString("{\"customer\":\"alice\",\"lines\":[]}")).build();
                HttpResponse<String> r = CLIENT.send(post, HttpResponse.BodyHandlers.ofString());
                boolean ok = r.statusCode() == 422 && r.body().equals("{\"error\":\"" + argv[2] + "\"}");
                System.out.printf("{\"valid\":%b,\"status\":%d}%n", ok, r.statusCode());
            }
            default -> {
                int rounds = Integer.parseInt(argv[1]), load = Integer.parseInt(argv[2]);
                List<Variant> variants = new ArrayList<>();
                for (int i = 3; i < argv.length; i++) {
                    String[] f = argv[i].split("\\|", 3);
                    variants.add(new Variant(f[0], expected(f[1]), List.of(f[2].split(" "))));
                }
                // Прогрев клиента на первом варианте: первый замер не платит за загрузку HttpClient.
                Process warm = start(variants.get(0).cmd(), 17999, ProcessBuilder.Redirect.DISCARD);
                try {
                    URI w = URI.create("http://127.0.0.1:17999/orders/1");
                    if (first(warm, w, System.nanoTime(), "warm") == null) throw new IllegalStateException("warm: процесс завершился");
                    for (int i = 0; i < 2000; i++) get(w);
                } finally {
                    stop(warm);
                }
                int port = 18080;
                for (int r = 0; r < rounds; r++) {
                    List<Variant> order = new ArrayList<>();
                    for (int i = 0; i < variants.size(); i++) order.add(variants.get((i + r / 2) % variants.size()));
                    if (r % 2 == 1) java.util.Collections.reverse(order);
                    for (int i = 0; i < order.size(); i++) {
                        System.out.println(run(order.get(i), r, i, load, port++));
                        System.out.flush();
                    }
                }
            }
        }
    }
}
