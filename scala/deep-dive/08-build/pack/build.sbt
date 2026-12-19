// Сборка и упаковка сервиса серии (статья 8). Исходники — те же, что в ../../service: каждый модуль здесь смотрит
// в каталог src/main/scala модуля сервиса (или его копии — переменная SVC), а плагины упаковки подключены только
// к этой сборке: sbt-assembly 2.5.0 — fat-jar, sbt-native-packager 1.13.0 — раскладка lib/ и Docker-образ по слоям.
ThisBuild / scalaVersion := "3.9.0"
ThisBuild / scalacOptions ++= Seq("-deprecation", "-feature")

val svc = file(sys.env.getOrElse("SVC", "../../service"))
def from(m: String) = Seq(Compile / unmanagedSourceDirectories := Seq(svc / m / "src" / "main" / "scala"))

lazy val domain = project.settings(from("domain"))

lazy val plain = project.dependsOn(domain).settings(from("plain"),
  Compile / mainClass := Some("shop.plain.Main"))

lazy val `web-http4s` = project.dependsOn(domain).enablePlugins(JavaAppPackaging, DockerPlugin).settings(from("web-http4s"),
  Compile / mainClass := Some("shop.webce.Main"),
  // Базовый образ — jlink-рантайм стенда (docker/Dockerfile.runtime); имя задаёт проба.
  dockerBaseImage := sys.env.getOrElse("RUNTIME_IMAGE", "scala-pack-runtime:local"),
  libraryDependencies ++= Seq(
    "org.http4s"    %% "http4s-ember-server" % "0.23.38",
    "org.http4s"    %% "http4s-dsl"          % "0.23.38",
    "org.http4s"    %% "http4s-circe"        % "0.23.38",
    "io.circe"      %% "circe-generic"       % "0.14.16",
    "org.typelevel" %% "log4cats-noop"       % "2.8.0",
  ))

lazy val `web-zio` = project.dependsOn(domain).settings(from("web-zio"),
  Compile / mainClass := Some("shop.webzio.Main"),
  libraryDependencies ++= Seq(
    "dev.zio" %% "zio-http" % "3.11.6",
    "dev.zio" %% "zio-json" % "1.0.0",
  ))

// Зонды статьи: PekkoBoot (те же библиотеки Pekko, что в модуле pekko сервиса) и Structural (структурный тип).
lazy val probe = project.settings(
  libraryDependencies ++= Seq(
    "org.apache.pekko" %% "pekko-actor-typed"            % "1.7.1",
    "org.apache.pekko" %% "pekko-stream"                 % "1.7.1",
    "org.apache.pekko" %% "pekko-cluster-sharding-typed" % "1.7.1",
  ))

// Стратегия слияния fat-jar — переменная MERGE: default (умолчание sbt-assembly), naive («первый файл для всего»,
// частый совет) или careful (точечные правила ниже).
val merge = sys.env.getOrElse("MERGE", "default")
ThisBuild / assemblyMergeStrategy := {
  val default = (ThisBuild / assemblyMergeStrategy).value
  merge match {
    case "naive" => (_: String) => MergeStrategy.first
    case "careful" => {
      case "module-info.class"                                            => MergeStrategy.discard
      case PathList("META-INF", "versions", _, "module-info.class")       => MergeStrategy.discard
      case PathList("META-INF", "versions", _, "OSGI-INF", "MANIFEST.MF") => MergeStrategy.discard
      case "META-INF/io.netty.versions.properties"                        => MergeStrategy.concat
      case x                                                              => default(x)
    }
    case _ => default
  }
}
// careful: аннотация @unroll с Scala 3.7 входит в scala-library — отдельный артефакт с тем же классом лишний.
ThisBuild / excludeDependencies ++= (if (merge == "careful") Seq(ExclusionRule("com.lihaoyi", "unroll-annotation_3")) else Nil)
