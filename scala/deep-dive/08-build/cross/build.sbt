// Кросс-версии (статья 8): Scala 2.13 поверх модуля на Scala 3 и смешение суффиксов _3 и _2.13 одной библиотеки.
// У каждого отказа — контроль, который при тех же исходниках собирается и работает.
ThisBuild / scalaVersion := "3.9.0"
val svc = file("../../service")
val domainSrc = Compile / unmanagedSourceDirectories := Seq(svc / "domain" / "src" / "main" / "scala")
def shared(dir: String) = Compile / unmanagedSourceDirectories := Seq(file(dir) / "src" / "main" / "scala")

// Модуль domain сервиса на Scala 3.9.0 и он же на Scala 3.7.4 (стандартная библиотека 3.7 — ещё scala-library 2.13).
lazy val domain   = project.settings(domainSrc)
lazy val domain37 = project.settings(domainSrc, scalaVersion := "3.7.4")

// Один и тот же Legacy.scala на Scala 2.13.18 c -Ytasty-reader поверх каждого из них; legacyUnsafe — поверх 3.9.0,
// но с отключённой проверкой sbt (allowUnsafeScalaLibUpgrade).
lazy val legacy       = project.dependsOn(domain).settings(scalaVersion := "2.13.18", scalacOptions += "-Ytasty-reader", shared("legacy"))
lazy val legacyUnsafe = project.dependsOn(domain).settings(scalaVersion := "2.13.18", scalacOptions += "-Ytasty-reader", shared("legacy"),
  allowUnsafeScalaLibUpgrade := true)
lazy val legacy37     = project.dependsOn(domain37).settings(scalaVersion := "2.13.18", scalacOptions += "-Ytasty-reader", shared("legacy"))

// circe-core для Scala 3 и circe-parser, взятый в сборке для 2.13 (for3Use2_13), против circe целиком для Scala 3.
lazy val mixed = project.settings(shared("mixed"), libraryDependencies ++= Seq(
  "io.circe" %% "circe-core" % "0.14.16",
  ("io.circe" %% "circe-parser" % "0.14.16").cross(CrossVersion.for3Use2_13)))
lazy val pure = project.settings(shared("mixed"), libraryDependencies ++= Seq(
  "io.circe" %% "circe-core"   % "0.14.16",
  "io.circe" %% "circe-parser" % "0.14.16"))
