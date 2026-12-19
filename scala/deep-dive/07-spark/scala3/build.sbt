// Spark 4.2.0 из Scala 3.9.0: артефактов Spark под Scala 3 нет, берутся сборки под 2.13 (CrossVersion.for3Use2_13).
//   frames    — DataFrame и RDD с лямбдой: собирается ли и считает ли то же, что модуль на Scala 2.13;
//   frames37  — тот же код на Scala 3.7.4: последняя версия Scala 3 со стандартной библиотекой 2.13 (с 3.8 — своя, собранная Scala 3);
//   implicits — Dataset через spark.implicits (.as[Order]): энкодеры Spark выводятся через TypeTag из Scala 2;
//   encoders  — Dataset через сторонние энкодеры для Scala 3 (spark-scala3-encoders 0.3.2, собраны под Spark 3.5.5);
//   encoders37 — то же на Scala 3.7.4: на 3.9 сессия Spark не создаётся, и об энкодерах опыт ничего бы не сказал.
ThisBuild / scalaVersion := "3.9.0"
ThisBuild / exportJars := true

lazy val staged = Seq(stage := {
  val lib = target.value / "stage" / "lib"
  IO.delete(lib.getParentFile)
  (Runtime / fullClasspath).value.files.foreach(f => IO.copyFile(f, lib / f.getName))
  lib
})
lazy val stage = taskKey[File]("jar'ы проекта и зависимостей в target/stage/lib")

val sparkSql = ("org.apache.spark" %% "spark-sql" % "4.2.0").cross(CrossVersion.for3Use2_13)

lazy val frames = project.in(file("frames")).settings(staged, libraryDependencies += sparkSql)
lazy val frames37 = project.in(file("frames37")).settings(staged, scalaVersion := "3.7.4", libraryDependencies += sparkSql,
  Compile / unmanagedSourceDirectories += (frames / Compile / scalaSource).value)
lazy val implicits = project.in(file("implicits")).settings(staged, libraryDependencies += sparkSql)
lazy val encoders = project.in(file("encoders")).settings(staged,
  libraryDependencies ++= Seq(sparkSql, "io.github.vincenzobaz" %% "spark-scala3-encoders" % "0.3.2"))
lazy val encoders37 = project.in(file("encoders37")).settings(staged, scalaVersion := "3.7.4",
  libraryDependencies ++= Seq(sparkSql, "io.github.vincenzobaz" %% "spark-scala3-encoders" % "0.3.2"),
  Compile / unmanagedSourceDirectories += (encoders / Compile / scalaSource).value)
