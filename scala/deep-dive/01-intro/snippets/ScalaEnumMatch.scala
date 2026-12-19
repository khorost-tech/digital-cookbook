enum State:
  case Created, Reserved, Paid, Shipped

// Shipped не разобран: match по enum.
def name(s: State): String = s match
  case State.Created  => "created"
  case State.Reserved => "reserved"
  case State.Paid     => "paid"
