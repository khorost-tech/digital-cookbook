import zio.*

enum ReserveError:
  case OutOfStock, WarehouseDown

def reserve: IO[ReserveError, Unit] = ZIO.fail(ReserveError.OutOfStock)

def endpoint(handler: UIO[Unit]): UIO[Unit] = handler

// Обработан только один вид ошибки.
def wired = endpoint(reserve.catchAll {
  case ReserveError.OutOfStock => ZIO.unit
})
