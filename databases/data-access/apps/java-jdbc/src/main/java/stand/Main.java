// Сырой SQL в Java: JDBC и драйвер PostgreSQL. Соединение по умолчанию — autocommit: каждый оператор сам себе транзакция.
// Протокол стенда: перед сценарием и после него — запрос-маркер, по маркерам стенд считает запросы в логе PostgreSQL.
package stand;

import java.sql.*;
import java.util.*;

public class Main {
    static final String APP = "java-jdbc";
    static Connection c;

    static void mark(String edge, String scenario) throws SQLException {
        try (Statement s = c.createStatement()) { s.execute("SELECT 'da-mark " + edge + " " + APP + " " + scenario + "'"); }
    }
    static long count(String sql) throws SQLException {
        try (Statement s = c.createStatement(); ResultSet r = s.executeQuery(sql)) { r.next(); return r.getLong(1); }
    }
    static void exec(String sql) throws SQLException {
        try (Statement s = c.createStatement()) { s.execute(sql); }
    }
    static String q(String s) { return "\"" + s + "\""; }
    static void emit(String scenario, String fields) {
        System.out.println("{" + q("scenario") + ":" + q(scenario) + (fields.isEmpty() ? "" : "," + fields) + "}");
    }
    static void reset() throws SQLException { exec("DELETE FROM tag"); exec("INSERT INTO tag (name) VALUES ('dup')"); }
    static String batchResult(String code) throws SQLException {
        return q("persisted") + ":" + count("SELECT count(*) FROM tag WHERE name <> 'dup'") + "," + q("error_code") + ":" + q(code);
    }
    // три вставки по одной через один PreparedStatement; код SQLSTATE первой ошибки
    static String insertEach(String... names) {
        try (PreparedStatement p = c.prepareStatement("INSERT INTO tag (name) VALUES (?)")) {
            for (String n : names) { p.setString(1, n); p.executeUpdate(); }
            return "";
        } catch (SQLException e) { return e.getSQLState(); }
    }

    public static void main(String[] args) throws Exception {
        c = DriverManager.getConnection(System.getenv("JDBC_URL") + "&ApplicationName=" + APP);

        count("SELECT count(*) FROM book");
        mark("begin", "probe");
        count("SELECT count(*) FROM author");
        count("SELECT count(*) FROM author");
        mark("end", "probe");
        emit("probe", "");

        // list — один LEFT JOIN (автор без книг тоже нужен), сборка в коде по id автора
        mark("begin", "list");
        Map<Long, String> names = new TreeMap<>();
        Map<Long, List<String>> books = new TreeMap<>();
        int total = 0;
        try (PreparedStatement p = c.prepareStatement(
                 "SELECT a.id, a.name, b.id, b.title FROM author a LEFT JOIN book b ON b.author_id = a.id ORDER BY a.id, b.id");
             ResultSet r = p.executeQuery()) {
            while (r.next()) {
                long aid = r.getLong(1);
                names.put(aid, r.getString(2));
                List<String> bs = books.computeIfAbsent(aid, k -> new ArrayList<>());
                long bid = r.getLong(3);
                if (!r.wasNull()) { bs.add(bid + "=" + r.getString(4)); total++; }
            }
        }
        mark("end", "list");
        List<String> parts = new ArrayList<>();
        names.forEach((id, n) -> parts.add(id + ":" + n + ":" + String.join(",", books.get(id))));
        emit("list", q("authors") + ":" + names.size() + "," + q("books_total") + ":" + total + "," + q("digest") + ":" + q(String.join(";", parts)));

        // batch — три вставки подряд в режиме по умолчанию (autocommit), третья нарушает UNIQUE
        reset();
        mark("begin", "batch");
        String code = insertEach("t1", "t2", "dup");
        mark("end", "batch");
        emit("batch", batchResult(code));

        // batch_ok — тот же путь без дубликата: контроль успешной записи
        reset();
        mark("begin", "batch_ok");
        code = insertEach("t1", "t2", "t3");
        mark("end", "batch_ok");
        emit("batch_ok", batchResult(code));

        // batch_tx — те же три вставки в явной транзакции: setAutoCommit(false), commit или rollback
        reset();
        mark("begin", "batch_tx");
        c.setAutoCommit(false);
        code = insertEach("t1", "t2", "dup");
        if (code.isEmpty()) c.commit(); else c.rollback();
        c.setAutoCommit(true);
        mark("end", "batch_tx");
        emit("batch_tx", batchResult(code));

        // batch_multirow — один многострочный INSERT в autocommit
        reset();
        mark("begin", "batch_multirow");
        code = "";
        try (PreparedStatement p = c.prepareStatement("INSERT INTO tag (name) VALUES (?), (?), (?)")) {
            p.setString(1, "t1"); p.setString(2, "t2"); p.setString(3, "dup"); p.executeUpdate();
        } catch (SQLException e) { code = e.getSQLState(); }
        mark("end", "batch_multirow");
        emit("batch_multirow", batchResult(code));

        // untyped — getObject: тип выбирает драйвер
        try (Statement s = c.createStatement(); ResultSet r = s.executeQuery("SELECT big, amount FROM measure WHERE id = 1")) {
            r.next();
            Object big = r.getObject(1), amount = r.getObject(2);
            emit("untyped", q("big_type") + ":" + q(big.getClass().getName()) + "," + q("big_text") + ":" + q(big.toString()) + ","
                + q("amount_type") + ":" + q(amount.getClass().getName()));
        }
        c.close();
    }
}
