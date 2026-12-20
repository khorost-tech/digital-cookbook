// Сырой SQL в Node: node-postgres (pg) и пул Pool. pool.query — autocommit: каждый вызов сам себе транзакция.
// Протокол стенда: перед сценарием и после него — запрос-маркер, по маркерам стенд считает запросы в логе PostgreSQL.
import pg from "pg";

const APP = "node-pg";
const pool = new pg.Pool({ connectionString: process.env.DATABASE_URL, application_name: APP });
const mark = (edge, scenario) => pool.query(`SELECT 'da-mark ${edge} ${APP} ${scenario}'`);
const emit = (scenario, data = {}) => console.log(JSON.stringify({ scenario, ...data }));
const kind = (x) => (typeof x === "object" ? x.constructor.name : typeof x);
const reset = async () => {
  await pool.query("DELETE FROM tag");
  await pool.query("INSERT INTO tag (name) VALUES ('dup')");
};
const result = async (code) => ({
  persisted: Number((await pool.query("SELECT count(*) FROM tag WHERE name <> 'dup'")).rows[0].count),
  error_code: code,
});
// вставки по одной через переданный клиент (пул — autocommit, клиент в транзакции — внутри неё)
const insertEach = async (client, ...names) => {
  try {
    for (const name of names) await client.query("INSERT INTO tag (name) VALUES ($1)", [name]);
    return "";
  } catch (e) {
    return e.code;
  }
};

await pool.query("SELECT count(*) FROM book");
await mark("begin", "probe");
await pool.query("SELECT count(*) FROM author");
await pool.query("SELECT count(*) FROM author");
await mark("end", "probe");
emit("probe");

// list — один LEFT JOIN (автор без книг тоже нужен), сборка в коде по id автора;
// bigint pg отдаёт строкой — id сравниваются как числа после Number(), они малы
await mark("begin", "list");
const { rows } = await pool.query(
  "SELECT a.id AS aid, a.name, b.id AS bid, b.title FROM author a LEFT JOIN book b ON b.author_id = a.id ORDER BY a.id, b.id");
await mark("end", "list");
const authors = new Map();
for (const r of rows) {
  const a = authors.get(Number(r.aid)) ?? { name: r.name, books: [] };
  authors.set(Number(r.aid), a);
  if (r.bid !== null) a.books.push([Number(r.bid), r.title]);
}
const digest = [...authors.entries()].sort((x, y) => x[0] - y[0])
  .map(([id, a]) => `${id}:${a.name}:` + a.books.sort((x, y) => x[0] - y[0]).map(([b, t]) => `${b}=${t}`).join(",")).join(";");
emit("list", { authors: authors.size, books_total: rows.filter((r) => r.bid !== null).length, digest });

// batch — три pool.query подряд (autocommit), третья нарушает UNIQUE
await reset();
await mark("begin", "batch");
let code = await insertEach(pool, "t1", "t2", "dup");
await mark("end", "batch");
emit("batch", await result(code));

// batch_ok — тот же путь без дубликата: контроль успешной записи
await reset();
await mark("begin", "batch_ok");
code = await insertEach(pool, "t1", "t2", "t3");
await mark("end", "batch_ok");
emit("batch_ok", await result(code));

// batch_tx — те же три вставки в явной транзакции на одном клиенте пула
await reset();
await mark("begin", "batch_tx");
const client = await pool.connect();
await client.query("BEGIN");
code = await insertEach(client, "t1", "t2", "dup");
await client.query(code ? "ROLLBACK" : "COMMIT");
client.release();
await mark("end", "batch_tx");
emit("batch_tx", await result(code));

// batch_multirow — один многострочный INSERT (autocommit)
await reset();
await mark("begin", "batch_multirow");
code = "";
try {
  await pool.query("INSERT INTO tag (name) VALUES ($1), ($2), ($3)", ["t1", "t2", "dup"]);
} catch (e) {
  code = e.code;
}
await mark("end", "batch_multirow");
emit("batch_multirow", await result(code));

// untyped — строка результата: типы выбирает pg
const m = (await pool.query("SELECT big, amount FROM measure WHERE id = 1")).rows[0];
emit("untyped", { big_type: kind(m.big), big_text: String(m.big), amount_type: kind(m.amount) });
await pool.end();
