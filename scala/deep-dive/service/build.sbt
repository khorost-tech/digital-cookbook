// Сервис «заказы и резерв товара» на всю серию: чистая предметная область и два эффектных стека поверх неё.
// domain — правила без эффектов; plain — HTTP на JDK; ce — Cats Effect + http4s; doobie — данные на Doobie;
// zio — ZIO + ZIO-HTTP; quill — данные на Quill; foundations — типы как проектирование (статья 2); effects — эффект-системы (статья 3); web-http4s и web-zio — один API на двух стеках (статья 4); pekko — акторы и стримы (статья 6); spark — Spark на Scala 2.13 (статья 7).
ThisBuild / scalaVersion := "3.9.0"
ThisBuild / scalacOptions ++= Seq("-deprecation", "-feature", "-Wunused:all")
ThisBuild / exportJars := true

// stage: runtime-classpath модуля (свой jar, jar'ы модулей-зависимостей и библиотеки) → target/stage/lib.
// Так запускается каждый вариант сервиса: java -cp 'lib/*' <главный класс>.
lazy val stage = taskKey[File]("runtime-classpath модуля в target/stage/lib")
lazy val staged = Seq(stage := {
  val lib = target.value / "stage" / "lib"
  IO.delete(lib.getParentFile)
  (Runtime / fullClasspath).value.files.foreach(f => IO.copyFile(f, lib / f.getName))
  lib
})

lazy val domain = project.in(file("domain"))

// Тот же HTTP-сервер, что у близнецов на Java и Kotlin в 01-intro: только JDK и стандартная библиотека Scala.
lazy val plain = project.in(file("plain")).dependsOn(domain).settings(staged)

lazy val ce = project.in(file("ce")).dependsOn(domain).settings(staged,
  libraryDependencies ++= Seq(
    "org.typelevel"  %% "cats-effect"         % "3.7.1",
    "co.fs2"         %% "fs2-core"            % "3.14.0",
    "org.http4s"     %% "http4s-ember-server" % "0.23.38",
    "org.http4s"     %% "http4s-dsl"          % "0.23.38",
    "org.typelevel"  %% "log4cats-noop"       % "2.8.0",
  )
)

// Статья 2: заказ с состоянием в типе, opaque types, своя деривация typeclass'а — поверх той же предметной области.
lazy val foundations = project.in(file("foundations")).dependsOn(domain).settings(staged)

// Статья 3: один сценарий на Cats Effect, ZIO и Future — отмена, ресурсы, таймаут; цена файбера.
lazy val effects = project.in(file("effects")).settings(staged,
  libraryDependencies ++= Seq(
    "org.typelevel" %% "cats-effect" % "3.7.1",
    "dev.zio"       %% "zio"         % "2.1.27",
  )
)

// Статья 4: один API заказов на http4s и на ZIO-HTTP — контракт, потоковое тело, нагрузка.
lazy val `web-http4s` = project.in(file("web-http4s")).dependsOn(domain).settings(staged,
  libraryDependencies ++= Seq(
    "org.http4s"    %% "http4s-ember-server" % "0.23.38",
    "org.http4s"    %% "http4s-dsl"          % "0.23.38",
    "org.http4s"    %% "http4s-circe"        % "0.23.38",
    "io.circe"      %% "circe-generic"       % "0.14.16",
    "org.typelevel" %% "log4cats-noop"       % "2.8.0",
  )
)

lazy val `web-zio` = project.in(file("web-zio")).dependsOn(domain).settings(staged,
  libraryDependencies ++= Seq(
    "dev.zio" %% "zio-http" % "3.11.6",
    "dev.zio" %% "zio-json" % "1.0.0",
  )
)

// Статья 6: акторы и стримы на Pekko 1.7.1 (2.0.0 вышла 02.11 — моложе двух недель на момент стенда).
lazy val pekko = project.in(file("pekko")).settings(staged,
  libraryDependencies ++= Seq(
    "org.apache.pekko" %% "pekko-actor-typed" % "1.7.1",
    "org.apache.pekko" %% "pekko-stream"      % "1.7.1",
    "org.apache.pekko" %% "pekko-cluster-sharding-typed" % "1.7.1",
  )
)

// Статья 7: Spark 4.2.0 — на Scala 2.13: Scala API Spark требует ту же версию Scala, с которой он собран (2.13.18).
// 4.2.1 (Maven Central 21.10) не берётся: PySpark 4.2.1 вышел 27.10 — моложе двух недель, а сравнение со Scala — на одной версии.
lazy val spark = project.in(file("spark")).settings(staged,
  scalaVersion := "2.13.18",
  scalacOptions := Seq("-deprecation", "-feature"),
  libraryDependencies += "org.apache.spark" %% "spark-sql" % "4.2.0",
)

// Слой данных Cats Effect отдельно от HTTP — симметрично паре zio / quill.
lazy val doobie = project.in(file("doobie")).dependsOn(domain).settings(staged,
  libraryDependencies ++= Seq(
    "org.typelevel" %% "cats-effect"     % "3.7.1",
    "org.tpolecat"  %% "doobie-core"     % "1.0.0-RC12",
    "org.tpolecat"  %% "doobie-postgres" % "1.0.0-RC12",
    "org.tpolecat"  %% "doobie-hikari"   % "1.0.0-RC12",
    // Те же драйвер и пул, что у модуля quill: замер сравнивает библиотеки, а не версии пула и драйвера.
    "org.postgresql" % "postgresql"      % "42.7.14",
    "com.zaxxer"     % "HikariCP"        % "7.0.2",
  )
)

// ZIO-HTTP и Quill разведены по модулям: quill-jdbc-zio 4.8.6 (последняя, 07.2025) тянет zio-json 0.7.1, а
// zio-http 3.11.6 через zio-schema-json 1.8.7 — zio-json 1.0.0; по early-semver это несовместимые линии,
// и sbt отказывается их сводить. Разбор — в статье о доступе к данным.
lazy val zio = project.in(file("zio")).dependsOn(domain).settings(staged,
  libraryDependencies ++= Seq(
    "dev.zio" %% "zio"      % "2.1.27",
    "dev.zio" %% "zio-http" % "3.11.6",
  )
)

lazy val quill = project.in(file("quill")).dependsOn(domain).settings(staged,
  libraryDependencies ++= Seq(
    "dev.zio"        %% "zio"            % "2.1.27",
    "io.getquill"    %% "quill-jdbc-zio" % "4.8.6",
    "org.postgresql"  % "postgresql"     % "42.7.14",
    // quill-jdbc тянет HikariCP 5.1.0; для сравнения с doobie-hikari — тот же 7.0.2.
    "com.zaxxer"      % "HikariCP"       % "7.0.2",
  )
)
