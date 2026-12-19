package org.apache.spark

// Шина событий SparkContext доставляет их слушателям асинхронно. Дождаться, пока она опустеет, можно только изнутри
// пакета org.apache.spark (метод private[spark]) — так делают тесты самого Spark. Без этого метрики задач читались бы
// раньше, чем дошли.
object BusAccess {
  def drain(sc: SparkContext): Unit = sc.listenerBus.waitUntilEmpty()
}
