enum State:
  case Created, Reserved, Paid, Shipped

sealed trait Cmd
case object Reserve extends Cmd
final case class Pay(cents: Long) extends Cmd
final case class Ship(code: String) extends Cmd

// Контроль: всё разобрано.
def name(c: Cmd): String = c match
  case Reserve => "reserve"
  case Pay(_)  => "pay"
  case Ship(_) => "ship"

def name(s: State): String = s match
  case State.Created  => "created"
  case State.Reserved => "reserved"
  case State.Paid     => "paid"
  case State.Shipped  => "shipped"
