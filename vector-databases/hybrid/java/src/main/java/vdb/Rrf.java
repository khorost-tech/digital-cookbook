package vdb;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Reciprocal Rank Fusion двух прогонов: скор документа — сумма 1/(60 + место),
 * при равенстве — лексикографически меньший id, top-100 на запрос.
 *
 * <pre>java vdb.Rrf лексика.tsv вектор.tsv выход.tsv</pre>
 */
public final class Rrf {
    static final int K = 60, DEPTH = 100;

    public static void main(String[] args) throws IOException {
        var a = read(Path.of(args[0]));
        var b = read(Path.of(args[1]));
        var out = new StringBuilder();
        var queries = new ArrayList<>(a.keySet());
        for (var q : b.keySet()) if (!a.containsKey(q)) queries.add(q);
        for (var q : queries) {
            Map<String, Double> score = new HashMap<>();
            for (var list : List.of(a.getOrDefault(q, List.of()), b.getOrDefault(q, List.of()))) {
                for (int i = 0; i < list.size(); i++) score.merge(list.get(i), 1.0 / (K + i + 1), Double::sum);
            }
            var docs = new ArrayList<>(score.keySet());
            docs.sort((x, y) -> {
                int c = Double.compare(score.get(y), score.get(x));
                return c != 0 ? c : x.compareTo(y);
            });
            for (int i = 0; i < Math.min(DEPTH, docs.size()); i++) {
                out.append(q).append('\t').append(docs.get(i)).append('\t').append(i + 1).append('\n');
            }
        }
        Files.writeString(Path.of(args[2]), out);
    }

    static Map<String, List<String>> read(Path p) throws IOException {
        Map<String, List<String>> out = new LinkedHashMap<>();
        for (var line : Files.readAllLines(p)) {
            if (line.isEmpty()) continue;
            var f = line.split("\t");
            out.computeIfAbsent(f[0], k -> new ArrayList<>()).add(f[1]);
        }
        return out;
    }
}
