import shop.Line
import shop.foundations.{OrderRow, Repository}

// Подсунуть репозиторию свою строку «оплачен», минуя чтение из хранилища.
def forged(lines: List[Line]) = Repository.open().parse(OrderRow(1L, "alice", lines, "Paid"))
