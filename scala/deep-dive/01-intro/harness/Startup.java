import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;

/**
 * Старт вариантов сервиса: от запуска JVM до первого верного ответа, память и загруженные классы.
 *
 *   java Startup <раундов> <запросов под нагрузкой> <имя=главный-класс=каталог-lib>...
 *
 * Каждый раунд запускает все варианты по очереди; порядок сдвигается от раунда к раунду и разворачивается
 * в нечётных раундах (ABBA), чтобы прогрев хоста не доставался одному варианту. Клиент прогревается
 * на собственном сервере до первого замера. Ответ проверяется строго: статус 200, ровно один заголовок Content-Type
 * со значением ровно application/json, тело — массив байт, равный эталону в UTF-8 (без декодирования).
 * Строка JSON на каждый запуск.
 */
public final class Startup {
    static final String EXPECTED = "{\"id\":1,\"customer\":\"alice\",\"state\":\"Shipped\",\"totalCents\":7200,"
            + "\"lines\":[{\"sku\":\"sku-1\",\"qty\":2,\"priceCents\":1500},{\"sku\":\"sku-2\",\"qty\":1,\"priceCents\":4200}]}";
    static final byte[] EXPECTED_BYTES = EXPECTED.getBytes(java.nio.charset.StandardCharsets.UTF_8);
    static final List<String> JVM_FLAGS = List.of("-XX:+UseSerialGC", "-Xmx256m");
    static final HttpClient CLIENT = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(Duration.ofMillis(200)).build();

    record Variant(String name, String main, String lib) {}

    static boolean valid(HttpResponse<byte[]> r) {
        return r.statusCode() == 200 && r.headers().allValues("content-type").equals(List.of("application/json"))
                && java.util.Arrays.equals(EXPECTED_BYTES, r.body());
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

    /** Классы: разобранные с диска (parsed), взятые из CDS-архива JDK (shared), загруженные загрузчиком приложения (app). */
    static String classes(long pid) throws Exception {
        String jcmd = Path.of(ProcessHandle.current().info().command().orElseThrow()).resolveSibling("jcmd").toString();
        Process p = new ProcessBuilder(jcmd, Long.toString(pid), "PerfCounter.print").redirectErrorStream(true).start();
        String out = new String(p.getInputStream().readAllBytes());
        p.waitFor();
        java.util.Map<String, String> c = new java.util.HashMap<>();
        for (String line : out.split("\n")) {
            int eq = line.indexOf('=');
            if (eq > 0) c.put(line.substring(0, eq), line.substring(eq + 1).trim());
        }
        for (String k : List.of("java.cls.loadedClasses", "java.cls.sharedLoadedClasses", "sun.cls.appClassLoadCount"))
            if (!c.containsKey(k)) throw new IllegalStateException("нет " + k + ":\n" + out);
        return String.format("{\"parsed\":%s,\"shared\":%s,\"app\":%s}", c.get("java.cls.loadedClasses"),
                c.get("java.cls.sharedLoadedClasses"), c.get("sun.cls.appClassLoadCount"));
    }

    /** Строка для JSON-отчёта: кавычки, обратная косая и управляющие символы экранируются. */
    static String jsonString(String v) {
        StringBuilder b = new StringBuilder("\"");
        for (char c : v.toCharArray()) {
            if (c == '"' || c == '\\') b.append('\\').append(c);
            else if (c < 0x20) b.append(String.format("\\u%04x", (int) c));
            else b.append(c);
        }
        return b.append('"').toString();
    }

    static void serve(HttpServer s, String path, String type, byte[] body) {
        s.createContext(path, ex -> {
            ex.getResponseHeaders().add("Content-Type", type);
            ex.sendResponseHeaders(200, body.length);
            ex.getResponseBody().write(body);
            ex.close();
        });
    }

    /** Прогрев клиента и самопроверка валидатора: верный ответ принят, подделки — тело в UTF-16LE, тип application/jsonx
     *  и тип с параметром в кавычках — отвергнуты; последний заодно проверяет экранирование заголовка в отчёте. */
    static String warmClient() throws Exception {
        HttpServer s = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        serve(s, "/orders/1", "application/json", EXPECTED_BYTES);
        serve(s, "/utf16", "application/json", EXPECTED.getBytes(java.nio.charset.StandardCharsets.UTF_16LE));
        serve(s, "/jsonx", "application/jsonx", EXPECTED_BYTES);
        serve(s, "/quoted", "application/json; charset=\"utf-8\"", EXPECTED_BYTES);
        s.start();
        String base = "http://127.0.0.1:" + s.getAddress().getPort();
        URI uri = URI.create(base + "/orders/1");
        for (int i = 0; i < 3000; i++) if (!valid(get(uri))) throw new IllegalStateException("прогрев клиента");
        boolean utf16 = valid(get(URI.create(base + "/utf16"))), jsonx = valid(get(URI.create(base + "/jsonx")));
        HttpResponse<byte[]> quoted = get(URI.create(base + "/quoted"));
        s.stop(0);
        return String.format("{\"selftest\":true,\"accepts_expected\":true,\"accepts_utf16le\":%b,\"accepts_jsonx\":%b,"
                        + "\"accepts_quoted\":%b,\"quoted_content_type\":%s}", utf16, jsonx, valid(quoted),
                jsonString(String.join("|", quoted.headers().allValues("content-type"))));
    }

    static String run(Variant v, int round, int position, int load, int port) throws Exception {
        List<String> cmd = new ArrayList<>();
        cmd.add(ProcessHandle.current().info().command().orElseThrow());
        cmd.addAll(JVM_FLAGS);
        cmd.addAll(List.of("-cp", v.lib() + "/*", v.main()));
        ProcessBuilder pb = new ProcessBuilder(cmd).redirectErrorStream(true).redirectOutput(ProcessBuilder.Redirect.DISCARD);
        pb.environment().put("PORT", Integer.toString(port));
        URI uri = URI.create("http://127.0.0.1:" + port + "/orders/1");
        long t0 = System.nanoTime();
        Process p = pb.start();
        int attempts = 0;
        try {
            HttpResponse<byte[]> first = null;
            while (first == null) {
                if (!p.isAlive()) throw new IllegalStateException(v.name() + ": процесс завершился, код " + p.exitValue());
                if (System.nanoTime() - t0 > 30_000_000_000L) throw new IllegalStateException(v.name() + ": нет ответа 30 с");
                attempts++;
                try {
                    first = get(uri);
                } catch (IOException e) {
                    Thread.sleep(5);
                }
            }
            long firstNs = System.nanoTime() - t0;
            boolean firstValid = valid(first);
            String contentType = String.join("|", first.headers().allValues("content-type"));
            long rssFirst = rssKb(p.pid());
            String classesFirst = classes(p.pid());
            int bad = 0;
            long l0 = System.nanoTime();
            for (int i = 0; i < load; i++) if (!valid(get(uri))) bad++;
            long loadNs = System.nanoTime() - l0;
            long rssLoad = rssKb(p.pid());
            String classesLoad = classes(p.pid());
            return String.format("{\"variant\":\"%s\",\"round\":%d,\"position\":%d,\"first_valid\":%b,\"content_type\":%s,\"attempts\":%d,"
                            + "\"first_ms\":%.1f,\"rss_first_kb\":%d,\"classes_first\":%s,\"load\":%d,\"bad\":%d,"
                            + "\"load_ms\":%.1f,\"rss_load_kb\":%d,\"classes_load\":%s}",
                    v.name(), round, position, firstValid, jsonString(contentType), attempts, firstNs / 1e6, rssFirst, classesFirst, load, bad,
                    loadNs / 1e6, rssLoad, classesLoad);
        } finally {
            p.destroy();
            if (!p.waitFor(10, java.util.concurrent.TimeUnit.SECONDS)) p.destroyForcibly().waitFor();
        }
    }

    public static void main(String[] argv) throws Exception {
        int rounds = Integer.parseInt(argv[0]), load = Integer.parseInt(argv[1]);
        List<Variant> variants = new ArrayList<>();
        for (int i = 2; i < argv.length; i++) {
            String[] f = argv[i].split("=", 3);
            variants.add(new Variant(f[0], f[1], f[2]));
        }
        System.out.println(warmClient());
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
