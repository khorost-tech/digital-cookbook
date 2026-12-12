package vdb;

import com.pgvector.PGvector;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.DriverManager;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;

/**
 * Контрольный набор монитора на Java: первые 100 запросов истины, hnsw.ef_search = 40,
 * recall@10 против истины точного перебора — то же, что `obench canary`.
 *
 * <pre>java vdb.Canary /data/quora jdbc:postgresql://pg:5432/vdb</pre>
 */
public final class Canary {
    static final int DIM = 384, K = 10, GT_K = 100, N = 100;

    public static void main(String[] args) throws Exception {
        Path root = Path.of(args[0]);
        var q = ByteBuffer.wrap(Files.readAllBytes(root.resolve("queries.f32"))).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer();
        var gt = ByteBuffer.wrap(Files.readAllBytes(root.resolve("gt.i32"))).order(ByteOrder.LITTLE_ENDIAN);
        List<Integer> rows = Files.readAllLines(root.resolve("gt.rows")).stream().map(String::trim).map(Integer::parseInt).toList();
        double rec = 0;
        try (var conn = DriverManager.getConnection(args[1], "postgres", "pg")) {
            PGvector.addVectorType(conn);
            try (var st = conn.createStatement()) {
                st.execute("SET hnsw.ef_search = 40");
            }
            try (var ps = conn.prepareStatement("SELECT id FROM docs ORDER BY emb <#> ? LIMIT 10")) {
                for (int i = 0; i < N; i++) {
                    float[] v = new float[DIM];
                    q.get(rows.get(i) * DIM, v);
                    ps.setObject(1, new PGvector(v));
                    var truth = new HashSet<Integer>();
                    for (int j = 0; j < K; j++) truth.add(gt.getInt(4 * (i * GT_K + j)));
                    int hit = 0;
                    try (var rs = ps.executeQuery()) {
                        while (rs.next()) if (truth.contains(rs.getInt(1))) hit++;
                    }
                    rec += hit / (double) K;
                }
            }
        }
        System.out.println(String.format(Locale.ROOT, "{\"cmd\": \"canary\", \"queries\": %d, \"recall_at_10\": %.4f}", N, rec / N));
    }
}
