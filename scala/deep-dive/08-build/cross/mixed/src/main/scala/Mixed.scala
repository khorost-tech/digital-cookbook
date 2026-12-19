// Разбор JSON circe-parser'ом: собирается и с circe одного суффикса, и (если бы sbt позволил) со смешанными.
@main def mixed(): Unit = println(io.circe.parser.parse("""{"a":1}"""))
