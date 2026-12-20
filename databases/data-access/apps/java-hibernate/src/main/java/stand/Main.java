// ORM в Java: Hibernate ORM (Jakarta Persistence) без Spring. Сущности — классы с аннотациями, изменения отслеживает
// контекст персистентности (dirty checking), запись — при коммите транзакции.
// Протокол стенда: перед сценарием и после него — запрос-маркер, по маркерам стенд считает запросы в логе PostgreSQL.
package stand;

import jakarta.persistence.*;
import java.sql.SQLException;
import java.util.*;

public class Main {
    static final String APP = "java-hibernate";
    static EntityManagerFactory emf;
    static EntityManager em;

    static void mark(String edge, String scenario) {
        em.createNativeQuery("SELECT 'da-mark " + edge + " " + APP + " " + scenario + "'").getSingleResult();
    }
    static void exec(String sql) {
        em.getTransaction().begin(); em.createNativeQuery(sql).executeUpdate(); em.getTransaction().commit();
    }
    static String q(String s) { return "\"" + s + "\""; }
    static void emit(String scenario, String fields) {
        System.out.println("{" + q("scenario") + ":" + q(scenario) + (fields.isEmpty() ? "" : "," + fields) + "}");
    }
    // авторы с книгами в каноническом виде стенда: по id автора, книги по id
    static String digest(List<Author> authors) {
        List<String> parts = new ArrayList<>();
        authors.stream().sorted(Comparator.comparing(a -> a.id)).forEach(a -> {
            List<String> bs = new ArrayList<>();
            a.books.stream().sorted(Comparator.comparing(b -> b.id)).forEach(b -> bs.add(b.id + "=" + b.title));
            parts.add(a.id + ":" + a.name + ":" + String.join(",", bs));
        });
        return String.join(";", parts);
    }
    static int total(List<Author> authors) { int n = 0; for (Author a : authors) n += a.books.size(); return n; }
    // итоговые значения строки — нативным запросом, мимо контекста персистентности
    static String row(String table, long id, String... cols) {
        Object[] r = (Object[]) em.createNativeQuery("SELECT " + String.join(", ", cols) + " FROM " + table + " WHERE id = " + id).getSingleResult();
        List<String> f = new ArrayList<>();
        for (int i = 0; i < cols.length; i++) f.add(q(cols[i]) + ":" + q(String.valueOf(r[i])));
        return "{" + String.join(",", f) + "}";
    }
    static String sqlState(Throwable e) {
        for (Throwable t = e; t != null; t = t.getCause()) if (t instanceof SQLException s) return s.getSQLState();
        return "";
    }
    // классы исключения и всех его причин — по ним стенд узнаёт механизм отказа
    static String chain(Throwable e) {
        List<String> names = new ArrayList<>();
        for (Throwable t = e; t != null; t = t.getCause()) names.add(q(t.getClass().getSimpleName()));
        return "[" + String.join(",", names) + "]";
    }
    static void reset() { exec("DELETE FROM tag"); exec("INSERT INTO tag (name) VALUES ('dup')"); }
    static String batch(String... names) {
        em.clear();
        try {
            em.getTransaction().begin();
            for (String t : names) em.persist(new Tag(t));
            em.getTransaction().commit();
            return "";
        } catch (RuntimeException e) {
            if (em.getTransaction().isActive()) em.getTransaction().rollback();
            return sqlState(e);
        }
    }
    static String batchResult(String code) {
        em.clear();
        return q("persisted") + ":" + em.createNativeQuery("SELECT count(*) FROM tag WHERE name <> 'dup'").getSingleResult() + "," + q("error_code") + ":" + q(code);
    }

    public static void main(String[] args) {
        emf = Persistence.createEntityManagerFactory("stand", Map.of(
            "jakarta.persistence.jdbc.url", System.getenv("JDBC_URL") + "&ApplicationName=" + APP));
        em = emf.createEntityManager();

        em.createQuery("select count(b) from Book b").getSingleResult();
        mark("begin", "probe");
        em.createNativeQuery("SELECT count(*) FROM author").getSingleResult();
        em.createNativeQuery("SELECT count(*) FROM author").getSingleResult();
        mark("end", "probe");
        emit("probe", "");

        // list — связь явно: left join fetch (автор без книг тоже нужен)
        em.clear();
        mark("begin", "list");
        List<Author> authors = em.createQuery("select a from Author a left join fetch a.books order by a.id", Author.class).getResultList();
        String d = digest(authors); int n = total(authors);
        mark("end", "list");
        emit("list", q("authors") + ":" + authors.size() + "," + q("books_total") + ":" + n + "," + q("digest") + ":" + q(d));

        // list_inner — тот же запрос с join fetch: это внутреннее соединение
        em.clear();
        mark("begin", "list_inner");
        List<Author> inner = em.createQuery("select a from Author a join fetch a.books order by a.id", Author.class).getResultList();
        mark("end", "list_inner");
        emit("list_inner", q("authors") + ":" + inner.size());

        // naive — без join fetch: коллекция LAZY загружается при обращении к a.books
        em.clear();
        mark("begin", "naive");
        List<Author> plain = em.createQuery("select a from Author a order by a.id", Author.class).getResultList();
        n = total(plain);
        mark("end", "naive");
        emit("naive", q("books_total") + ":" + n);

        // update — загрузить, поменять одно поле, закоммитить: изменение находит dirty checking
        em.clear();
        mark("begin", "update");
        em.getTransaction().begin();
        Author a = em.find(Author.class, 1L);
        a.name = "renamed";
        em.getTransaction().commit();
        mark("end", "update");
        em.clear();
        emit("update", q("after") + ":" + row("author", 1, "name", "bio"));
        exec("UPDATE author SET name = 'author-1' WHERE id = 1");

        // lost_update — два писателя (два EntityManager) загрузили автора 2: первый меняет имя, второй — биографию
        EntityManager e1 = emf.createEntityManager(), e2 = emf.createEntityManager();
        Author w1 = e1.find(Author.class, 2L), w2 = e2.find(Author.class, 2L);
        mark("begin", "lost_update");
        e1.getTransaction().begin(); w1.name = "writer-a"; e1.getTransaction().commit();
        e2.getTransaction().begin(); w2.bio = "writer-b"; e2.getTransaction().commit();
        mark("end", "lost_update");
        e1.close(); e2.close();
        em.clear();
        emit("lost_update", q("after") + ":" + row("author", 2, "name", "bio"));
        exec("UPDATE author SET name = 'author-2', bio = 'bio-2' WHERE id = 2");

        // version — то же с версией строки (@Version): второй писатель получает конфликт
        e1 = emf.createEntityManager(); e2 = emf.createEntityManager();
        Doc d1 = e1.find(Doc.class, 1L), d2 = e2.find(Doc.class, 1L);
        mark("begin", "version");
        e1.getTransaction().begin(); d1.title = "writer-a"; e1.getTransaction().commit();
        String conflict = "[]";
        try {
            e2.getTransaction().begin(); d2.body = "writer-b"; e2.getTransaction().commit();
        } catch (RuntimeException ex) {
            conflict = chain(ex);
            if (e2.getTransaction().isActive()) e2.getTransaction().rollback();
        }
        mark("end", "version");
        e1.close(); e2.close();
        em.clear();
        // отрицательный контроль: та же запись через соединение к закрытому порту — ошибка есть, но не конфликт версии
        String negative = "[]";
        try {
            var bad = Persistence.createEntityManagerFactory("stand", Map.of(
                "jakarta.persistence.jdbc.url", System.getenv("JDBC_URL").replace("data-access-pg/", "data-access-pg:1/"),
                "hibernate.dialect", "org.hibernate.dialect.PostgreSQLDialect"));
            EntityManager e3 = bad.createEntityManager();
            e3.getTransaction().begin(); e3.find(Doc.class, 1L).body = "writer-c"; e3.getTransaction().commit();
        } catch (RuntimeException ex) { negative = chain(ex); }
        emit("version", q("supported") + ":true," + q("conflict_chain") + ":" + conflict + "," + q("negative_chain") + ":" + negative + ","
            + q("after") + ":" + row("doc", 1, "title", "body"));
        exec("UPDATE doc SET title = 'title-0', body = 'body-0', version = 0 WHERE id = 1");

        // batch — три persist в одной транзакции (её открывает код), третья запись нарушает UNIQUE
        reset();
        mark("begin", "batch");
        String code = batch("t1", "t2", "dup");
        mark("end", "batch");
        emit("batch", batchResult(code));

        // batch_ok — тот же путь без дубликата: контроль успешной записи
        reset();
        mark("begin", "batch_ok");
        code = batch("t1", "t2", "t3");
        mark("end", "batch_ok");
        emit("batch_ok", batchResult(code));

        // untyped — нативный запрос без класса результата: Object[] с типами по выбору Hibernate и драйвера
        Object[] r = (Object[]) em.createNativeQuery("SELECT big, amount FROM measure WHERE id = 1").getSingleResult();
        emit("untyped", q("big_type") + ":" + q(r[0].getClass().getName()) + "," + q("big_text") + ":" + q(r[0].toString()) + ","
            + q("amount_type") + ":" + q(r[1].getClass().getName()));
        em.close(); emf.close();
    }
}
