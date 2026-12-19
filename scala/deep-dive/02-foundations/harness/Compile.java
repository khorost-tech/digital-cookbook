import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.PrintStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;
import java.util.spi.ToolProvider;
import java.util.stream.Stream;

/**
 * Копия харнесса статьи 1 (01-intro/harness/Compile.java) с одним отличием: classpath для scalac и javac дополняется
 * переменной окружения EXTRA_CP — jar'ами модуля foundations, против которого компилируются фрагменты статьи 2.
 *
 * Компиляция одних и тех же исходников javac, scalac (Scala 3) и kotlinc внутри одной JVM.
 *
 *   build <lang> <out-dir> <src...>          → один прогон, классы и app.jar в out-dir; JSON с размерами
 *   bench <lang> <src...>                    → прогрев до устойчивой медианы; JSON с первым прогоном и медианой
 *   check <lang> <src> [флаги компилятора...] → исход компиляции: ok / warning / error и тексты диагностик
 *
 * Компиляторы Scala и Kotlin грузятся из /work/01-intro/toolchain/<scalac|kotlinc>/target/stage/lib,
 * рантайм Kotlin — из .../kotlinrt/target/stage/lib. javac — из JDK.
 *
 * Цель байткода у всех трёх — JDK 25: javac — по умолчанию, kotlinc — -jvm-target 25, scalac — -java-output-version 25
 * (по умолчанию Scala 3.9 пишет байткод JDK 17). build сообщает версии class-файлов.
 */
public final class Compile {
    static final Path TOOLCHAIN = Path.of("/work/01-intro/toolchain");
    static final int WINDOW = 5, MIN_RUNS = 40, MAX_RUNS = 150, MEASURED = 15;
    static final double STABLE = 0.03;

    record Result(boolean ok, int errors, int warnings, String output) {}

    interface Compiler { Result compile(Path out, List<String> flags, List<Path> sources) throws Exception; }

    static List<Path> jars(String sub) throws IOException {
        try (Stream<Path> s = Files.list(TOOLCHAIN.resolve(sub).resolve("target/stage/lib"))) {
            return s.filter(p -> p.toString().endsWith(".jar")).sorted().toList();
        }
    }

    static String cp(List<Path> jars) {
        return String.join(":", jars.stream().map(Path::toString).toList());
    }

    static URLClassLoader loader(List<Path> jars) throws Exception {
        URL[] urls = new URL[jars.size()];
        for (int i = 0; i < urls.length; i++) urls[i] = jars.get(i).toUri().toURL();
        return new URLClassLoader(urls, ClassLoader.getPlatformClassLoader());
    }

    static int count(String text, String marker) {
        int n = 0;
        for (String line : text.split("\n")) if (line.contains(marker)) n++;
        return n;
    }

    static Compiler javac() {
        ToolProvider tool = ToolProvider.findFirst("javac").orElseThrow();
        return (out, flags, sources) -> {
            List<String> args = new ArrayList<>(List.of("-d", out.toString()));
            String extra = System.getenv().getOrDefault("EXTRA_CP", "");
            if (!extra.isEmpty()) args.addAll(List.of("-classpath", extra));
            args.addAll(flags);
            sources.forEach(p -> args.add(p.toString()));
            StringWriter text = new StringWriter();
            PrintWriter w = new PrintWriter(text);
            int code = tool.run(w, w, args.toArray(String[]::new));
            w.flush();
            String o = text.toString();
            return new Result(code == 0, count(o, ": error:"), count(o, ": warning:"), o);
        };
    }

    static Compiler scalac() throws Exception {
        List<Path> compiler = jars("scalac");
        List<Path> library = compiler.stream().filter(p -> p.getFileName().toString().startsWith("scala-library")
                || p.getFileName().toString().startsWith("scala3-library")).toList();
        ClassLoader cl = loader(compiler);
        Class<?> main = Class.forName("dotty.tools.dotc.Main", true, cl);
        var process = main.getMethod("process", String[].class);
        return (out, flags, sources) -> {
            String extra = System.getenv().getOrDefault("EXTRA_CP", "");
            String classpath = extra.isEmpty() ? cp(library) : cp(library) + ":" + extra;
            List<String> args = new ArrayList<>(List.of("-d", out.toString(), "-classpath", classpath, "-color:never",
                    "-java-output-version", "25"));
            args.addAll(flags);
            sources.forEach(p -> args.add(p.toString()));
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            PrintStream saveOut = System.out, saveErr = System.err, cap = new PrintStream(buf, true);
            Object reporter;
            System.setOut(cap);
            System.setErr(cap);
            try {
                reporter = process.invoke(null, (Object) args.toArray(String[]::new));
            } finally {
                System.setOut(saveOut);
                System.setErr(saveErr);
            }
            int errors = (int) reporter.getClass().getMethod("errorCount").invoke(reporter);
            int warnings = (int) reporter.getClass().getMethod("warningCount").invoke(reporter);
            return new Result(errors == 0, errors, warnings, buf.toString());
        };
    }

    static Compiler kotlinc() throws Exception {
        ClassLoader cl = loader(jars("kotlinc"));
        Class<?> k2 = Class.forName("org.jetbrains.kotlin.cli.jvm.K2JVMCompiler", true, cl);
        var exec = k2.getMethod("exec", PrintStream.class, String[].class);
        String runtime = cp(jars("kotlinrt"));
        return (out, flags, sources) -> {
            List<String> args = new ArrayList<>(List.of("-d", out.toString(), "-no-stdlib", "-no-reflect",
                    "-classpath", runtime, "-jvm-target", "25"));
            args.addAll(flags);
            sources.forEach(p -> args.add(p.toString()));
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            PrintStream cap = new PrintStream(buf, true);
            Object code = exec.invoke(k2.getDeclaredConstructor().newInstance(), cap, (Object) args.toArray(String[]::new));
            String o = buf.toString();
            return new Result("OK".equals(code.toString()), count(o, "error:"), count(o, "warning:"), o);
        };
    }

    static Compiler compiler(String lang) throws Exception {
        return switch (lang) {
            case "java" -> javac();
            case "scala" -> scalac();
            case "kotlin" -> kotlinc();
            default -> throw new IllegalArgumentException(lang);
        };
    }

    static void clean(Path dir) throws IOException {
        if (Files.exists(dir)) try (Stream<Path> s = Files.walk(dir)) {
            for (Path p : s.sorted(Comparator.reverseOrder()).toList()) Files.delete(p);
        }
        Files.createDirectories(dir);
    }

    static long median(List<Long> xs) {
        List<Long> s = new ArrayList<>(xs);
        s.sort(null);
        int n = s.size();
        return n % 2 == 1 ? s.get(n / 2) : (s.get(n / 2 - 1) + s.get(n / 2)) / 2;
    }

    static String json(String s) {
        return "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\"";
    }

    public static void main(String[] argv) throws Exception {
        String mode = argv[0], lang = argv[1];
        Compiler c = compiler(lang);
        switch (mode) {
            case "build" -> {
                Path out = Path.of(argv[2]);
                Path classes = out.resolve("classes");
                clean(out);
                Files.createDirectories(classes);
                List<Path> sources = Arrays.stream(argv, 3, argv.length).map(Path::of).toList();
                Result r = c.compile(classes, List.of(), sources);
                if (!r.ok()) throw new IllegalStateException(r.output());
                long files = 0, bytes = 0;
                java.util.TreeSet<Integer> majors = new java.util.TreeSet<>();
                try (Stream<Path> s = Files.walk(classes)) {
                    for (Path p : s.filter(p -> p.toString().endsWith(".class")).toList()) {
                        files++;
                        bytes += Files.size(p);
                        byte[] head = Files.readAllBytes(p);
                        majors.add(((head[6] & 0xff) << 8) | (head[7] & 0xff));
                    }
                }
                Path jar = out.resolve("lib/app.jar");
                Files.createDirectories(jar.getParent());
                int code = ToolProvider.findFirst("jar").orElseThrow().run(System.out, System.err,
                        "--create", "--file", jar.toString(), "--date", "2026-01-01T00:00:00Z", "-C", classes.toString(), ".");
                if (code != 0) throw new IllegalStateException("jar " + code);
                System.out.printf("{\"lang\":\"%s\",\"class_files\":%d,\"class_bytes\":%d,\"jar_bytes\":%d,\"warnings\":%d,\"class_majors\":%s}%n",
                        lang, files, bytes, Files.size(jar), r.warnings(), majors);
            }
            case "bench" -> {
                List<Path> sources = Arrays.stream(argv, 2, argv.length).map(Path::of).toList();
                Path out = Files.createTempDirectory("bench");
                List<Long> runs = new ArrayList<>();
                String stop = "max_runs";
                while (runs.size() < MAX_RUNS) {
                    clean(out);
                    long t0 = System.nanoTime();
                    Result r = c.compile(out, List.of(), sources);
                    runs.add(System.nanoTime() - t0);
                    if (!r.ok()) throw new IllegalStateException(r.output());
                    int n = runs.size();
                    if (n >= MIN_RUNS && n >= 2 * WINDOW) {
                        long last = median(runs.subList(n - WINDOW, n)), prev = median(runs.subList(n - 2 * WINDOW, n - WINDOW));
                        if (Math.abs(last - prev) <= STABLE * prev) { stop = "stable"; break; }
                    }
                }
                // Каждый замер после прогрева — полная перекомпиляция всех исходников в чистый каталог;
                // результат проверяется так же, как в прогреве: неуспешная компиляция обрывает прогон.
                List<Long> measured = new ArrayList<>();
                for (int i = 0; i < MEASURED; i++) {
                    clean(out);
                    long t0 = System.nanoTime();
                    Result r = c.compile(out, List.of(), sources);
                    measured.add(System.nanoTime() - t0);
                    if (!r.ok()) throw new IllegalStateException(r.output());
                }
                System.out.printf("{\"lang\":\"%s\",\"first_ms\":%.1f,\"warmup_runs\":%d,\"stop\":\"%s\",\"stable_ms\":%.1f,\"min_ms\":%.1f,\"measured_ok\":%d}%n",
                        lang, runs.get(0) / 1e6, runs.size(), stop, median(measured) / 1e6,
                        measured.stream().mapToLong(Long::longValue).min().orElseThrow() / 1e6, measured.size());
            }
            case "check" -> {
                Path src = Path.of(argv[2]);
                List<String> flags = Arrays.asList(argv).subList(3, argv.length);
                Path out = Files.createTempDirectory("check");
                Result r = c.compile(out, flags, List.of(src));
                String outcome = !r.ok() ? "error" : r.warnings() > 0 ? "warning" : "ok";
                System.out.printf("{\"lang\":\"%s\",\"source\":\"%s\",\"flags\":%s,\"outcome\":\"%s\",\"errors\":%d,\"warnings\":%d,\"output\":%s}%n",
                        lang, src.getFileName(), json(String.join(" ", flags)), outcome, r.errors(), r.warnings(), json(r.output()));
            }
            default -> throw new IllegalArgumentException(mode);
        }
    }
}
