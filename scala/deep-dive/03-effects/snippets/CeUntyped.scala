import cats.effect.IO

enum ReserveError extends Exception:
  case OutOfStock, WarehouseDown

def reserve: IO[Unit] = IO.raiseError(ReserveError.OutOfStock)

def endpoint(handler: IO[Unit]): IO[Unit] = handler

// IO[Unit] не говорит, что резерв может упасть: компилятор обработки не требует.
def wired = endpoint(reserve)
