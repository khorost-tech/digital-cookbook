package shop.ops

import cats.effect.{IO, IOApp, IOLocal}
import cats.syntax.all.*
import org.slf4j.MDC
import scala.concurrent.duration.*

// Контекст запроса между асинхронными границами: MDC (ThreadLocal) против IOLocal.
// N файберов записывают свой id, засыпают и читают его обратно.
object Ctx extends IOApp.Simple:
  val N = 2000

  val mdc: IO[(Int, Int, Int)] =
    (1 to N).toList.parTraverse { i =>
      IO(MDC.put("id", i.toString)) >> IO.sleep(5.millis) >> IO(Option(MDC.get("id")))
        .map(v => v.fold((0, 0, 1))(x => if x == i.toString then (1, 0, 0) else (0, 1, 0)))
    }.map(_.foldLeft((0, 0, 0))((a, b) => (a._1 + b._1, a._2 + b._2, a._3 + b._3)))

  val local: IO[(Int, Int, Int)] = IOLocal(0).flatMap { l =>
    (1 to N).toList.parTraverse { i =>
      l.set(i) >> IO.sleep(5.millis) >> l.get.map(v => if v == i then (1, 0, 0) else (0, 1, 0))
    }.map(_.foldLeft((0, 0, 0))((a, b) => (a._1 + b._1, a._2 + b._2, a._3 + b._3)))
  }

  val run: IO[Unit] =
    for
      m <- mdc
      l <- local
      _ <- IO.println(s"""{"probe":"ctx_ce","n":$N,"mdc":{"same":${m._1},"foreign":${m._2},"empty":${m._3}},"io_local":{"same":${l._1},"foreign":${l._2},"empty":${l._3}}}""")
    yield ()
