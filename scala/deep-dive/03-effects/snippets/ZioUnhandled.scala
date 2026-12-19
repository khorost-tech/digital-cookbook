import zio.*

enum ReserveError:
  case OutOfStock, WarehouseDown

def reserve: IO[ReserveError, Unit] = ZIO.fail(ReserveError.OutOfStock)

// Обработчику нельзя возвращать типизированную ошибку: UIO — эффект без неё (дефект и прерывание всё равно возможны).
def endpoint(handler: UIO[Unit]): UIO[Unit] = handler

// Ошибка резерва не обработана.
def wired = endpoint(reserve)
