// naive — авторы без include: в типе результата поля books нет, обращение к нему — ошибка компиляции TS2339.
// tsc всё равно выпускает JS (noEmitOnError: false); main.ts запускает его и записывает, что случилось во время выполнения.
import { prisma } from "./client.js";

export async function naive(): Promise<number> {
  const authors = await prisma.author.findMany({ orderBy: { id: "asc" } });
  return authors.reduce((n, a) => n + a.books.length, 0);
}
