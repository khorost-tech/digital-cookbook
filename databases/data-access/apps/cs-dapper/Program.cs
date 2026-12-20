// Сырой SQL в C#: Npgsql (ADO.NET) и Dapper — маппинг строк в объекты без отслеживания изменений.
// Соединение по умолчанию — autocommit: каждый оператор сам себе транзакция.
// Протокол стенда: перед сценарием и после него — запрос-маркер, по маркерам стенд считает запросы в логе PostgreSQL.
using System.Text.Json;
using Dapper;
using Npgsql;

const string App = "cs-dapper";
await using var conn = new NpgsqlConnection(Environment.GetEnvironmentVariable("CS") + ";Application Name=" + App);
conn.Open();
void Mark(string edge, string scenario) => conn.Execute($"SELECT 'da-mark {edge} {App} {scenario}'");
void Emit(string scenario, Dictionary<string, object?> data) { data["scenario"] = scenario; Console.WriteLine(JsonSerializer.Serialize(data)); }
void Reset() { conn.Execute("DELETE FROM tag"); conn.Execute("INSERT INTO tag (name) VALUES ('dup')"); }
Dictionary<string, object?> BatchResult(string code) =>
    new() { ["persisted"] = conn.ExecuteScalar<long>("SELECT count(*) FROM tag WHERE name <> 'dup'"), ["error_code"] = code };
// Execute со списком параметров: Dapper выполняет оператор по разу на элемент
string InsertEach(NpgsqlTransaction? tx, params string[] names) {
    try { conn.Execute("INSERT INTO tag (name) VALUES (@Name)", names.Select(n => new { Name = n }), tx); return ""; }
    catch (PostgresException e) { return e.SqlState; }
}

conn.ExecuteScalar<long>("SELECT count(*) FROM book");
Mark("begin", "probe");
conn.ExecuteScalar<long>("SELECT count(*) FROM author");
conn.ExecuteScalar<long>("SELECT count(*) FROM author");
Mark("end", "probe");
Emit("probe", new());

// list — один LEFT JOIN (автор без книг тоже нужен), сборка в коде по id автора
Mark("begin", "list");
var rows = conn.Query<(long Id, string Name, long? BookId, string? Title)>(
    "SELECT a.id, a.name, b.id, b.title FROM author a LEFT JOIN book b ON b.author_id = a.id ORDER BY a.id, b.id").ToList();
Mark("end", "list");
var groups = rows.GroupBy(r => r.Id).OrderBy(g => g.Key).ToList();
var digest = string.Join(";", groups.Select(g => g.Key + ":" + g.First().Name + ":" +
    string.Join(",", g.Where(r => r.BookId != null).OrderBy(r => r.BookId).Select(r => r.BookId + "=" + r.Title))));
Emit("list", new() { ["authors"] = groups.Count, ["books_total"] = rows.Count(r => r.BookId != null), ["digest"] = digest });

// batch — три вставки в режиме по умолчанию (autocommit), третья нарушает UNIQUE
Reset();
Mark("begin", "batch");
var code = InsertEach(null, "t1", "t2", "dup");
Mark("end", "batch");
Emit("batch", BatchResult(code));

// batch_ok — тот же путь без дубликата: контроль успешной записи
Reset();
Mark("begin", "batch_ok");
code = InsertEach(null, "t1", "t2", "t3");
Mark("end", "batch_ok");
Emit("batch_ok", BatchResult(code));

// batch_tx — те же три вставки в явной транзакции
Reset();
Mark("begin", "batch_tx");
using (var tx = conn.BeginTransaction()) {
    code = InsertEach(tx, "t1", "t2", "dup");
    if (code == "") tx.Commit(); else tx.Rollback();
}
Mark("end", "batch_tx");
Emit("batch_tx", BatchResult(code));

// batch_multirow — один многострочный INSERT в autocommit
Reset();
Mark("begin", "batch_multirow");
code = "";
try { conn.Execute("INSERT INTO tag (name) VALUES (@A), (@B), (@C)", new { A = "t1", B = "t2", C = "dup" }); }
catch (PostgresException e) { code = e.SqlState; }
Mark("end", "batch_multirow");
Emit("batch_multirow", BatchResult(code));

// untyped — dynamic-строка Dapper: типы выбирает Npgsql
var row = (IDictionary<string, object>)conn.QuerySingle("SELECT big, amount FROM measure WHERE id = 1");
Emit("untyped", new() { ["big_type"] = row["big"].GetType().FullName, ["big_text"] = row["big"].ToString(), ["amount_type"] = row["amount"].GetType().FullName });
