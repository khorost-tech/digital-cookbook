// Компиляторы и рантайм Kotlin для сравнения в статье 1 — из Maven Central тем же sbt, без установки на хост.
// stage кладёт classpath каждого подпроекта в <подпроект>/target/stage/lib.
ThisBuild / scalaVersion := "3.9.0"

lazy val stage = taskKey[File]("classpath подпроекта в target/stage/lib")
lazy val staged = Seq(
  autoScalaLibrary := false,
  crossPaths := false,
  stage := {
    val lib = target.value / "stage" / "lib"
    IO.delete(lib.getParentFile)
    (Compile / dependencyClasspath).value.files.foreach(f => IO.copyFile(f, lib / f.getName))
    lib
  })

lazy val scalac   = project.settings(staged, libraryDependencies += "org.scala-lang" % "scala3-compiler_3" % "3.9.0")
lazy val kotlinc  = project.settings(staged, libraryDependencies += "org.jetbrains.kotlin" % "kotlin-compiler-embeddable" % "2.4.21")
lazy val kotlinrt = project.settings(staged, libraryDependencies += "org.jetbrains.kotlin" % "kotlin-stdlib" % "2.4.21")
