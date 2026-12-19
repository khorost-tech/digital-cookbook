import shop.foundations.Encoder

// Два равноправных экземпляра одного типа в одной области видимости.
given plain: Encoder[Int] = _.toString
given quoted: Encoder[Int] = i => "\"" + i + "\""

def show = summon[Encoder[Int]].encode(42)
