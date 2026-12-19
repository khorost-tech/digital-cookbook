package shop.webce

import cats.effect.{IO, IOApp}
import fs2.{Stream, text}

// Сколько кусков выдаёт цепочка fs2 до HTTP-сервера: поэлементно и после chunkN(4096). Байты — одинаковые.
object ChunkProbe extends IOApp.Simple:
  val Lines = 10_000

  def stats(s: Stream[IO, Byte]): IO[(Long, Long)] =
    s.chunks.compile.fold((0L, 0L))((acc, c) => (acc._1 + 1, acc._2 + c.size))

  def run: IO[Unit] =
    val perElement = Stream.range(0, Lines).map(i => s"event $i\n").through(text.utf8.encode).covary[IO]
    val chunked = Stream.range(0, Lines).chunkN(4096).map(_.map(i => s"event $i\n").toList.mkString)
      .through(text.utf8.encode).covary[IO]
    for
      (pc, pb) <- stats(perElement)
      (cc, cb) <- stats(chunked)
      _ <- IO.println(s"""{"lines":$Lines,"per_element_chunks":$pc,"per_element_bytes":$pb,"chunked_chunks":$cc,"chunked_bytes":$cb}""")
    yield ()
