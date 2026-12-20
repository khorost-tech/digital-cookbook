// ORM в C#: Entity Framework Core с провайдером Npgsql. Сущности — классы, изменения отслеживает DbContext,
// запись — SaveChanges (одна транзакция на вызов). Ленивой загрузки по умолчанию нет: связи — Include.
// Протокол стенда: перед сценарием и после него — запрос-маркер, по маркерам стенд считает запросы в логе PostgreSQL.
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Npgsql;

const string App = "cs-efcore";
var cs = Environment.GetEnvironmentVariable("CS") + ";Application Name=" + App;
Stand Ctx() => new(cs);
void Mark(Stand c, string edge, string scenario) => c.Database.ExecuteSqlRaw($"SELECT 'da-mark {edge} {App} {scenario}'");
void Emit(string scenario, Dictionary<string, object?> data) { data["scenario"] = scenario; Console.WriteLine(JsonSerializer.Serialize(data)); }
string Digest(List<Author> authors) => string.Join(";", authors.OrderBy(a => a.Id).Select(a => a.Id + ":" + a.Name + ":" +
    string.Join(",", a.Books.OrderBy(b => b.Id).Select(b => b.Id + "=" + b.Title))));
// итоговые значения строки — сырым запросом, мимо отслеживания
Dictionary<string, string> Row(string table, long id, params string[] cols) {
    using var c = new NpgsqlConnection(cs);
    c.Open();
    using var cmd = new NpgsqlCommand($"SELECT {string.Join(", ", cols)} FROM {table} WHERE id = {id}", c);
    using var r = cmd.ExecuteReader();
    r.Read();
    return cols.Select((k, i) => (k, v: r.GetString(i))).ToDictionary(x => x.k, x => x.v);
}
// классы исключения и всех вложенных — по ним стенд узнаёт механизм отказа
List<string> Chain(Exception? e) { var l = new List<string>(); for (; e != null; e = e.InnerException) l.Add(e.GetType().Name); return l; }
void Raw(string sql) { using var c = Ctx(); c.Database.ExecuteSqlRaw(sql); }
void Reset() { Raw("DELETE FROM tag"); Raw("INSERT INTO tag (name) VALUES ('dup')"); }
long Persisted() { using var c = Ctx(); return c.Database.SqlQueryRaw<long>("SELECT count(*) AS \"Value\" FROM tag WHERE name <> 'dup'").AsEnumerable().First(); }
// AddRange и один SaveChanges; код SQLSTATE из вложенного PostgresException
string Batch(Stand c, params string[] names) {
    c.Tags.AddRange(names.Select(n => new Tag { Name = n }));
    try { c.SaveChanges(); return ""; }
    catch (DbUpdateException e) { return (e.InnerException as PostgresException)?.SqlState ?? "wrapped:" + e.InnerException?.GetType().Name; }
}

using (var c = Ctx()) {
    c.Books.Count();
    Mark(c, "begin", "probe");
    c.Authors.Count();
    c.Authors.Count();
    Mark(c, "end", "probe");
}
Emit("probe", new());

// list — связь явно: Include
using (var c = Ctx()) {
    Mark(c, "begin", "list");
    var authors = c.Authors.Include(a => a.Books).OrderBy(a => a.Id).ToList();
    Mark(c, "end", "list");
    Emit("list", new() { ["authors"] = authors.Count, ["books_total"] = authors.Sum(a => a.Books.Count), ["digest"] = Digest(authors) });
}

// naive — без Include: обращение к a.Books запросов не делает, коллекция остаётся пустой
using (var c = Ctx()) {
    Mark(c, "begin", "naive");
    var authors = c.Authors.OrderBy(a => a.Id).ToList();
    var total = authors.Sum(a => a.Books.Count);
    Mark(c, "end", "naive");
    Emit("naive", new() { ["books_total"] = total });
}

// update — загрузить, поменять одно поле, SaveChanges
using (var c = Ctx()) {
    Mark(c, "begin", "update");
    var a = c.Authors.Find(1L)!;
    a.Name = "renamed";
    c.SaveChanges();
    Mark(c, "end", "update");
}
Emit("update", new() { ["after"] = Row("author", 1, "name", "bio") });
Raw("UPDATE author SET name = 'author-1' WHERE id = 1");

// lost_update — два писателя (два DbContext) загрузили автора 2: первый меняет имя, второй — биографию
using (var c1 = Ctx()) using (var c2 = Ctx()) {
    var w1 = c1.Authors.Find(2L)!; var w2 = c2.Authors.Find(2L)!;
    Mark(c1, "begin", "lost_update");
    w1.Name = "writer-a"; c1.SaveChanges();
    w2.Bio = "writer-b"; c2.SaveChanges();
    Mark(c1, "end", "lost_update");
}
Emit("lost_update", new() { ["after"] = Row("author", 2, "name", "bio") });
Raw("UPDATE author SET name = 'author-2', bio = 'bio-2' WHERE id = 2");

// version — версия строки: [Timestamp] uint у Npgsql — системный столбец xmin; второй писатель получает конфликт
using (var c1 = Ctx()) using (var c2 = Ctx()) {
    var d1 = c1.Docs.Find(1L)!; var d2 = c2.Docs.Find(1L)!;
    Mark(c1, "begin", "version");
    d1.Title = "writer-a"; c1.SaveChanges();
    var conflict = new List<string>();
    try { d2.Body = "writer-b"; c2.SaveChanges(); }
    catch (Exception e) { conflict = Chain(e); }
    Mark(c1, "end", "version");
    // отрицательный контроль: та же запись через соединение к закрытому порту — ошибка есть, но не конфликт версии
    var negative = new List<string>();
    try {
        using var bad = new Stand(cs.Replace("Host=data-access-pg;", "Host=data-access-pg;Port=1;"));
        bad.Docs.Find(1L)!.Body = "writer-c";
        bad.SaveChanges();
    }
    catch (Exception e) { negative = Chain(e); }
    Emit("version", new() { ["supported"] = true, ["conflict_chain"] = conflict, ["negative_chain"] = negative, ["after"] = Row("doc", 1, "title", "body") });
}
Raw("UPDATE doc SET title = 'title-0', body = 'body-0', version = 0 WHERE id = 1");

// batch — AddRange и один SaveChanges, третья запись нарушает UNIQUE
Reset();
using (var c = Ctx()) {
    Mark(c, "begin", "batch");
    var code = Batch(c, "t1", "t2", "dup");
    Mark(c, "end", "batch");
    Emit("batch", new() { ["persisted"] = Persisted(), ["error_code"] = code });
}

// batch_ok — тот же путь без дубликата: контроль успешной записи
Reset();
using (var c = Ctx()) {
    Mark(c, "begin", "batch_ok");
    var code = Batch(c, "t1", "t2", "t3");
    Mark(c, "end", "batch_ok");
    Emit("batch_ok", new() { ["persisted"] = Persisted(), ["error_code"] = code });
}

// untyped — у EF Core нетипизированного чтения нет: SqlQueryRaw<T> требует тип результата
Emit("untyped", new() { ["big_type"] = null, ["big_text"] = null, ["amount_type"] = null });

[Table("author")]
class Author {
    [Column("id")] public long Id { get; set; }
    [Column("name")] public string Name { get; set; } = "";
    [Column("bio")] public string Bio { get; set; } = "";
    public List<Book> Books { get; set; } = new();
}

[Table("book")]
class Book {
    [Column("id")] public long Id { get; set; }
    [Column("author_id")] public long AuthorId { get; set; }
    [Column("title")] public string Title { get; set; } = "";
}

[Table("tag")]
class Tag {
    [Column("id")] public long Id { get; set; }
    [Column("name")] public string Name { get; set; } = "";
}

[Table("doc")]
class Doc {
    [Column("id")] public long Id { get; set; }
    [Column("title")] public string Title { get; set; } = "";
    [Column("body")] public string Body { get; set; } = "";
    [Timestamp] public uint Version { get; set; }
}

class Stand(string cs) : DbContext {
    public DbSet<Author> Authors => Set<Author>();
    public DbSet<Book> Books => Set<Book>();
    public DbSet<Tag> Tags => Set<Tag>();
    public DbSet<Doc> Docs => Set<Doc>();
    protected override void OnConfiguring(DbContextOptionsBuilder o) => o.UseNpgsql(cs);
}
