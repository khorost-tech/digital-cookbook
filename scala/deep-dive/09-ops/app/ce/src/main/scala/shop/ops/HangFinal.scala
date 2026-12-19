package shop.ops

import cats.effect.{IO, IOApp, Resource}

// Финализатор, который не завершается: что будет с процессом по SIGTERM. Срок задаёт -Dcats.effect.shutdown.hook.timeout.
object HangFinal extends IOApp.Simple:
  val run: IO[Unit] =
    Resource.make(IO.println("""{"event":"ready"}"""))(_ => IO.println("""{"event":"finalizer_start"}""") >> IO.never).useForever
