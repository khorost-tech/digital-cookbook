// Тестирование сервиса серии (статья 10). Версии — не моложе двух недель на 08.11.2026 (Weaver 0.13.1 вышел 06.11).
ThisBuild / scalaVersion := "3.9.0"
ThisBuild / scalacOptions ++= Seq("-deprecation", "-feature")

lazy val effects = project.settings(
  libraryDependencies ++= Seq(
    "org.typelevel" %% "cats-effect"       % "3.7.1",
    "dev.zio"       %% "zio"               % "2.1.27",
    "org.scalatest" %% "scalatest"         % "3.2.20" % Test,
    "org.scalameta" %% "munit"             % "1.3.6"  % Test,
    "org.typelevel" %% "munit-cats-effect" % "2.2.1"  % Test,
    "org.typelevel" %% "weaver-cats"       % "0.13.0" % Test,
    "dev.zio"       %% "zio-test"          % "2.1.27" % Test,
    "dev.zio"       %% "zio-test-sbt"      % "2.1.27" % Test,
  ),
  testFrameworks ++= Seq(new TestFramework("weaver.framework.CatsEffect"), new TestFramework("zio.test.sbt.ZTestFramework")),
)

val fw = Seq(new TestFramework("weaver.framework.CatsEffect"), new TestFramework("zio.test.sbt.ZTestFramework"))
val base = Seq(
  "org.typelevel" %% "cats-effect"         % "3.7.1",
  "dev.zio"       %% "zio"                 % "2.1.27",
  "org.scalameta" %% "munit"               % "1.3.6"  % Test,
  "org.typelevel" %% "munit-cats-effect"   % "2.2.1"  % Test,
  "org.typelevel" %% "weaver-cats"         % "0.13.0" % Test,
  "dev.zio"       %% "zio-test"            % "2.1.27" % Test,
  "dev.zio"       %% "zio-test-sbt"        % "2.1.27" % Test,
)
val domainSrc = Test / unmanagedSourceDirectories += file("../../service/domain/src/main/scala")

lazy val props = project.settings(domainSrc, libraryDependencies ++= base ++ Seq(
  "org.scalacheck" %% "scalacheck"      % "1.20.0" % Test,
  "org.scalameta"  %% "munit-scalacheck" % "1.3.1" % Test), testFrameworks ++= fw)
lazy val time = project.settings(libraryDependencies ++= base :+ ("org.typelevel" %% "cats-effect-testkit" % "3.7.1" % Test), testFrameworks ++= fw)
lazy val speed = project.settings(libraryDependencies ++= base, testFrameworks ++= fw)
lazy val doubles = project.settings(domainSrc, libraryDependencies ++= base :+ ("org.mockito" % "mockito-core" % "5.24.0" % Test), testFrameworks ++= fw)

// Настоящий Postgres на Testcontainers и analysis Doobie (те же версии, что в 05-data).
lazy val db = project.settings(Test / fork := true, libraryDependencies ++= Seq(
  "org.typelevel"  %% "cats-effect"       % "3.7.1",
  "org.tpolecat"   %% "doobie-core"       % "1.0.0-RC12",
  "org.tpolecat"   %% "doobie-postgres"   % "1.0.0-RC12",
  "org.tpolecat"   %% "doobie-munit"      % "1.0.0-RC12" % Test,
  "org.postgresql"  % "postgresql"        % "42.7.14",
  "org.scalameta"  %% "munit"             % "1.3.6"  % Test,
  "org.typelevel"  %% "munit-cats-effect" % "2.2.1"  % Test,
  "com.dimafeng"   %% "testcontainers-scala-postgresql" % "0.44.1" % Test,
))

// Тест задания Spark: local[2], результат и план (та же версия, что в 07-spark).
lazy val sparktest = project.settings(scalaVersion := "2.13.18", scalacOptions := Seq("-deprecation", "-feature"), Test / fork := true,
  Test / javaOptions ++= IO.read(file("../../07-spark/jvm-opts")).split("\\s+").filter(_.nonEmpty).toSeq,
  libraryDependencies ++= Seq("org.apache.spark" %% "spark-sql" % "4.2.0", "org.scalameta" %% "munit" % "1.3.6" % Test))
