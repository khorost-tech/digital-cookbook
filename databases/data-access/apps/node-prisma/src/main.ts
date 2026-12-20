// ORM в Node: Prisma 7 с драйвер-адаптером @prisma/adapter-pg. Типы клиента генерируются из schema.prisma,
// связи загружаются только по include, отслеживания изменений нет: запись — явным вызовом update/create.
// Протокол стенда: перед сценарием и после него — запрос-маркер, по маркерам стенд считает запросы в логе PostgreSQL.
import { readFileSync } from "node:fs";
import { Prisma } from "./generated/prisma/client.js";
import { mark, prisma } from "./client.js";
import { naive } from "./naive.js";

const emit = (scenario: string, data: Record<string, unknown> = {}) => console.log(JSON.stringify({ scenario, ...data }));
// имя класса в сборке Prisma минифицировано (Decimal2) — Decimal узнаётся через Prisma.Decimal.isDecimal
const kind = (x: unknown) => (Prisma.Decimal.isDecimal(x) ? "Prisma.Decimal" : typeof x === "object" && x !== null ? x.constructor.name : typeof x);

await prisma.book.count();
await mark("begin", "probe");
await prisma.$queryRawUnsafe("SELECT count(*) FROM author");
await prisma.$queryRawUnsafe("SELECT count(*) FROM author");
await mark("end", "probe");
emit("probe");

// list — связь явно: include
await mark("begin", "list");
const authors = await prisma.author.findMany({ include: { books: true }, orderBy: { id: "asc" } });
await mark("end", "list");
const digest = authors.map((a) => `${a.id}:${a.name}:` + [...a.books].sort((x, y) => Number(x.id - y.id)).map((b) => `${b.id}=${b.title}`).join(",")).join(";");
emit("list", { authors: authors.length, books_total: authors.reduce((n, a) => n + a.books.length, 0), digest });

// naive — результат tsc для naive.ts записан при сборке образа; JS выполняется как есть
const tsc = readFileSync("/app/naive-tsc.txt", "utf8");
await mark("begin", "naive");
let total: number | null = null, runtime = "";
try {
  total = await naive();
} catch (e) {
  runtime = (e as Error).constructor.name;
}
await mark("end", "naive");
emit("naive", { books_total: total, compile_error: tsc.match(/error (TS\d+)/)?.[1] ?? "", runtime_error: runtime });

// итоговые значения строки — сырым запросом
const row = async (table: string, id: number, ...cols: string[]) =>
  (await prisma.$queryRawUnsafe<Record<string, string>[]>(`SELECT ${cols.join(", ")} FROM ${table} WHERE id = ${id}`))[0];

// update — отслеживания изменений нет: идиоматичный путь — update с нужными полями
await mark("begin", "update");
await prisma.author.update({ where: { id: 1n }, data: { name: "renamed" } });
await mark("end", "update");
emit("update", { after: await row("author", 1, "name", "bio") });
await prisma.$executeRawUnsafe("UPDATE author SET name = 'author-1' WHERE id = 1");

// lost_update — два писателя: каждый пишет только своё поле через update
await mark("begin", "lost_update");
await prisma.author.update({ where: { id: 2n }, data: { name: "writer-a" } });
await prisma.author.update({ where: { id: 2n }, data: { bio: "writer-b" } });
await mark("end", "lost_update");
emit("lost_update", { after: await row("author", 2, "name", "bio") });
await prisma.$executeRawUnsafe("UPDATE author SET name = 'author-2', bio = 'bio-2' WHERE id = 2");

// version — встроенной версии строки нет: условие на версию пишется в where вручную
emit("version", { supported: false });

// batch — createMany, третья запись нарушает UNIQUE
const reset = async () => {
  await prisma.$executeRawUnsafe("DELETE FROM tag");
  await prisma.$executeRawUnsafe("INSERT INTO tag (name) VALUES ('dup')");
};
const batch = async (...names: string[]) => {
  try {
    await prisma.tag.createMany({ data: names.map((name) => ({ name })) });
    return "";
  } catch (e) {
    return e instanceof Prisma.PrismaClientKnownRequestError ? e.code : (e as Error).constructor.name;
  }
};
const persisted = () => prisma.tag.count({ where: { name: { not: "dup" } } });
await reset();
await mark("begin", "batch");
let code = await batch("t1", "t2", "dup");
await mark("end", "batch");
emit("batch", { persisted: await persisted(), error_code: code });

// batch_ok — тот же путь без дубликата: контроль успешной записи
await reset();
await mark("begin", "batch_ok");
code = await batch("t1", "t2", "t3");
await mark("end", "batch_ok");
emit("batch_ok", { persisted: await persisted(), error_code: code });

// untyped — $queryRaw без типа результата: значения десериализует Prisma
const [m] = await prisma.$queryRawUnsafe<Record<string, unknown>[]>("SELECT big, amount FROM measure WHERE id = 1");
emit("untyped", { big_type: kind(m.big), big_text: String(m.big), amount_type: kind(m.amount) });
await prisma.$disconnect();
