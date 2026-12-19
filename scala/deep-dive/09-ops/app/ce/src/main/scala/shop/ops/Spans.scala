package shop.ops

import cats.effect.{IO, IOApp}
import cats.syntax.all.*
import org.typelevel.otel4s.oteljava.testkit.OtelJavaTestkit
import org.typelevel.otel4s.trace.Tracer
import scala.jdk.CollectionConverters.*
import scala.concurrent.duration.*

// Контекст OpenTelemetry через otel4s (IOLocal): N параллельных «запросов», в каждом — дочерние спаны в parTraverse,
// после IO.sleep и в IO.blocking. Экспорт в память; проверяется, что родитель каждого спана — из того же запроса.
object Spans extends IOApp.Simple:
  val N = 200

  def request(i: Int)(using t: Tracer[IO]): IO[Unit] =
    t.span("request", org.typelevel.otel4s.Attribute("req", i.toLong)).surround {
      List("a", "b", "c").parTraverse_ { name =>
        t.span("child-" + name).surround(IO.sleep(2.millis) >> IO.blocking(()) >> t.span("leaf").surround(IO.cede))
      }
    }

  val run: IO[Unit] = OtelJavaTestkit.inMemory[IO]().use { kit =>
    for
      tracer <- kit.tracerProvider.get("shop")
      _ <- { given Tracer[IO] = tracer; (1 to N).toList.parTraverse_(request) }
      spans <- kit.finishedSpans
      byId = spans.map(s => s.getSpanId -> s).toMap
      roots = spans.filter(_.getName == "request")
      children = spans.filterNot(_.getName == "request")
      okParent = children.count(s => byId.get(s.getParentSpanId).exists(_.getTraceId == s.getTraceId))
      perTrace = spans.groupBy(_.getTraceId).values.map(_.size).toSet
      // Дерево каждого запроса: один корень, три дочерних спана разных имён, у каждого — один лист.
      trees = spans.groupBy(_.getTraceId).values.count { t =>
        val root = t.filter(_.getName == "request")
        val kids = t.filter(_.getName.startsWith("child-"))
        val leaves = t.filter(_.getName == "leaf")
        root.size == 1 && kids.size == 3 && leaves.size == 3 && kids.map(_.getName).toSet == Set("child-a", "child-b", "child-c") &&
        kids.forall(_.getParentSpanId == root.head.getSpanId) && leaves.map(_.getParentSpanId).toSet == kids.map(_.getSpanId).toSet
      }
      _ <- IO.println(s"""{"probe":"spans","n":$N,"spans":${spans.size},"roots":${roots.size},"traces":${spans.map(_.getTraceId).distinct.size},"children_with_parent_in_trace":$okParent,"children":${children.size},"spans_per_trace":[${perTrace.mkString(",")}],"valid_trees":$trees}""")
    yield ()
  }
