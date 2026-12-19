sealed trait Cmd
case object Reserve extends Cmd
final case class Pay(cents: Long) extends Cmd
final case class Ship(code: String) extends Cmd

// Ship не разобран: match по sealed-иерархии.
def name(c: Cmd): String = c match
  case Reserve => "reserve"
  case Pay(_)  => "pay"
