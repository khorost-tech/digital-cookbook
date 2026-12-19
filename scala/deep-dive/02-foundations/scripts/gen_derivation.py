"""Исходники для замера цены деривации → out/gen/{derived,manual}/Records.scala.

Одни и те же RECORDS case class'ов по шесть полей: в derived экземпляр Encoder выводит компилятор
(derives Encoder), в manual он написан руками через те же кодировщики полей. Детерминированно.

    python3 scripts/gen_derivation.py
"""
from pathlib import Path

RECORDS = 100
FIELDS = [('id', 'Long'), ('name', 'String'), ('qty', 'Int'), ('tags', 'List[String]'), ('state', 'OrderState'), ('cents', 'Long')]
OUT = Path(__file__).resolve().parents[1] / 'out' / 'gen'
HEAD = 'package gen\n\nimport shop.OrderState\nimport shop.foundations.Encoder\n\n'


def record(i):
    return 'final case class Rec%03d(%s)' % (i, ', '.join('%s: %s' % f for f in FIELDS))


def derived():
    return HEAD + ''.join(record(i) + ' derives Encoder\n' for i in range(RECORDS))


def manual():
    body = []
    for i in range(RECORDS):
        parts = ' + "," +\n      '.join('"\\"%s\\":" + summon[Encoder[%s]].encode(r.%s)' % (n, t, n) for n, t in FIELDS)
        body.append('%s\nobject Rec%03d:\n  given Encoder[Rec%03d] = r =>\n    "{" +\n      %s +\n    "}"\n' % (record(i), i, i, parts))
    return HEAD + '\n'.join(body)


def main():
    for name, text in (('derived', derived()), ('manual', manual())):
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        (d / 'Records.scala').write_text(text)
    print(OUT)


if __name__ == '__main__':
    main()
