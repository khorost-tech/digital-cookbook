package vdb;

import io.qdrant.client.QdrantClient;
import io.qdrant.client.QdrantGrpcClient;
import io.qdrant.client.grpc.Common.Filter;
import io.qdrant.client.grpc.Points.QueryPoints;
import io.qdrant.client.grpc.Points.SearchParams;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.stream.Collectors;

import static io.qdrant.client.ConditionFactory.matchKeyword;
import static io.qdrant.client.QueryFactory.nearest;

/**
 * Поиск Qdrant с фильтром по теме Java-клиентом — те же 200 запросов, что
 * `fbench dump`: тема запроса из topics.json, своя (same) или (тема + 5) mod 10.
 *
 * <pre>java vdb.Dump /data/quora /out/topics.json same</pre>
 */
public final class Dump {
    static final int DIM = 384, NQ = 200;

    public static void main(String[] args) throws Exception {
        Path root = Path.of(args[0]);
        String topicsJson = Files.readString(Path.of(args[1]));
        boolean other = args[2].equals("other");
        int[] qTopic = intArray(topicsJson, "\"query\":");
        var qb = ByteBuffer.wrap(Files.readAllBytes(root.resolve("queries.f32"))).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer();
        List<Integer> rows = Files.readAllLines(root.resolve("gt.rows")).stream().map(String::trim).map(Integer::parseInt).toList();
        var out = new ArrayList<String>();
        try (var c = new QdrantClient(QdrantGrpcClient.newBuilder("qdrant", 6334, false).build())) {
            for (int i = 0; i < NQ; i++) {
                float[] v = new float[DIM];
                qb.get(rows.get(i) * DIM, v);
                int t = other ? (qTopic[i] + 5) % 10 : qTopic[i];
                var res = c.queryAsync(QueryPoints.newBuilder().setCollectionName("docs").setQuery(nearest(v)).setLimit(10)
                        .setParams(SearchParams.newBuilder().setHnswEf(40))
                        .setFilter(Filter.newBuilder().addMust(matchKeyword("topic", "t" + t))).build()).get();
                out.add(res.stream().map(p -> String.valueOf(p.getId().getNum())).collect(Collectors.joining(", ", "[", "]")));
            }
        }
        System.out.println("{\"cmd\": \"dump\", \"mode\": \"" + args[2] + "\", \"ids\": [" + String.join(", ", out) + "]}");
        System.exit(0);
    }

    /** Массив целых после ключа в JSON без библиотек: «"query":[3,1,…]». */
    static int[] intArray(String json, String key) {
        int s = json.indexOf('[', json.indexOf(key)), e = json.indexOf(']', s);
        return Arrays.stream(json.substring(s + 1, e).split(",")).map(String::trim).mapToInt(Integer::parseInt).toArray();
    }
}
