// Эксплуатация сервиса на эффект-системах (статья 9): зонды на Cats Effect и на ZIO.
// Версии — не моложе двух недель на 08.11.2026 (otel4s 1.2.0 вышел 07.11, zio-opentelemetry RC14 — 26.10).
ThisBuild / scalaVersion := "3.9.0"
ThisBuild / scalacOptions ++= Seq("-deprecation", "-feature")
ThisBuild / exportJars := true

lazy val stage = taskKey[File]("runtime-classpath модуля в target/stage/lib")
lazy val staged = Seq(stage := {
  val lib = target.value / "stage" / "lib"
  IO.delete(lib.getParentFile)
  (Runtime / fullClasspath).value.files.foreach(f => IO.copyFile(f, lib / f.getName))
  lib
})

lazy val ce = project.settings(staged,
  libraryDependencies ++= Seq(
    "org.typelevel"  %% "cats-effect"            % "3.7.1",
    "org.http4s"     %% "http4s-ember-server"    % "0.23.38",
    "org.http4s"     %% "http4s-dsl"             % "0.23.38",
    "is.cir"         %% "ciris"                  % "3.15.2",
    "org.typelevel"  %% "log4cats-noop"          % "2.8.0",
    "org.typelevel"  %% "otel4s-oteljava"        % "1.1.0",
    "org.typelevel"  %% "otel4s-oteljava-testkit" % "1.1.0",
    "ch.qos.logback"  % "logback-classic"        % "1.6.5",
    "com.github.cb372" %% "cats-retry"           % "4.0.0",
  ))

lazy val zio = project.settings(staged,
  libraryDependencies ++= Seq(
    "dev.zio" %% "zio"      % "2.1.27",
    "dev.zio" %% "zio-http" % "3.11.6",
  ))
