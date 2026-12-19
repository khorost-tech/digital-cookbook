// Инкрементальная компиляция (Zinc): копии domain и web-http4s сервиса в ../out/zinc — их правит проба между командами.
ThisBuild / scalaVersion := "3.9.0"
val src = file("../out/zinc")

lazy val domain = project.settings(Compile / unmanagedSourceDirectories := Seq(src / "domain"))

lazy val web = project.dependsOn(domain).settings(
  Compile / unmanagedSourceDirectories := Seq(src / "web"),
  libraryDependencies ++= Seq(
    "org.http4s"    %% "http4s-ember-server" % "0.23.38",
    "org.http4s"    %% "http4s-dsl"          % "0.23.38",
    "org.http4s"    %% "http4s-circe"        % "0.23.38",
    "io.circe"      %% "circe-generic"       % "0.14.16",
    "org.typelevel" %% "log4cats-noop"       % "2.8.0",
  ))
