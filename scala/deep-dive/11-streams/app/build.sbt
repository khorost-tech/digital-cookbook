// Поток событий из Kafka на трёх библиотеках и Spark (статья 11). Версии — не моложе двух недель на 08.11.2026
// (zio-kafka 3.8.2 и 4.0.0 вышли 08.11, Spark 4.2.1 и 4.3.0 — в конце октября, остаёмся на версии статьи про Spark).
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

// lib — общий журнал и перехватчик фиксаций; клиент Kafka в нём Provided, в сборку не попадает: у каждой библиотеки свой kafka-clients (fs2-kafka — 3.9.1, Pekko Connectors — 3.9.2, zio-kafka — 4.3.2).
lazy val lib = project.settings(libraryDependencies += "org.apache.kafka" % "kafka-clients" % "3.9.1" % Provided)
lazy val tools = project.dependsOn(lib).settings(libraryDependencies += "org.apache.kafka" % "kafka-clients" % "4.3.1", staged)
lazy val fs2k = project.dependsOn(lib).settings(staged, libraryDependencies ++= Seq(
  "com.github.fd4s" %% "fs2-kafka" % "3.9.1"))
lazy val ziok = project.dependsOn(lib).settings(staged, libraryDependencies ++= Seq(
  "dev.zio" %% "zio-kafka" % "3.8.1"))
lazy val pekkok = project.dependsOn(lib).settings(staged, libraryDependencies ++= Seq(
  "org.apache.pekko" %% "pekko-connectors-kafka" % "1.2.0",
  "org.apache.pekko" %% "pekko-stream"           % "1.7.1"))

// Spark Structured Streaming: Scala 2.13.18, как в статье про Spark.
lazy val sparks = project.settings(staged, scalaVersion := "2.13.18", scalacOptions := Seq("-deprecation", "-feature"),
  libraryDependencies ++= Seq("org.apache.spark" %% "spark-sql" % "4.2.0", "org.apache.spark" %% "spark-sql-kafka-0-10" % "4.2.0"))
