// Сервис, которому нужны и ZIO-HTTP, и Quill: один граф зависимостей.
// quill-jdbc-zio 4.8.6 тянет zio-json 0.7.1, zio-http 3.11.6 через zio-schema-json — zio-json 1.0.0.
// Без переопределения sbt отказывает в update; переопределение задаётся при запуске:
//   set ThisBuild / libraryDependencySchemes += "dev.zio" %% "zio-json" % VersionScheme.Always
ThisBuild / scalaVersion := "3.9.0"
ThisBuild / exportJars := true

lazy val stage = taskKey[File]("runtime-classpath в target/stage/lib")

lazy val root = project.in(file(".")).settings(
  libraryDependencies ++= Seq(
    "dev.zio"        %% "zio-http"       % "3.11.6",
    "io.getquill"    %% "quill-jdbc-zio" % "4.8.6",
    "org.postgresql"  % "postgresql"     % "42.7.14",
  ),
  stage := {
    val lib = target.value / "stage" / "lib"
    IO.delete(lib.getParentFile)
    (Runtime / fullClasspath).value.files.foreach(f => IO.copyFile(f, lib / f.getName))
    lib
  },
)
