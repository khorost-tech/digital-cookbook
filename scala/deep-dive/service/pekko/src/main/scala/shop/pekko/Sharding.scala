package shop.pekko

import com.typesafe.config.ConfigFactory
import org.apache.pekko.actor.typed.scaladsl.AskPattern.*
import org.apache.pekko.cluster.sharding.ShardRegion.ClusterShardingStats
import org.apache.pekko.cluster.sharding.typed.GetClusterShardingStats
import org.apache.pekko.actor.typed.scaladsl.Behaviors
import org.apache.pekko.actor.typed.{ActorRef, ActorSystem, Behavior}
import org.apache.pekko.cluster.MemberStatus
import org.apache.pekko.cluster.sharding.typed.scaladsl.{ClusterSharding, Entity, EntityRef, EntityTypeKey}
import org.apache.pekko.cluster.typed.{Cluster, Leave}
import org.apache.pekko.util.Timeout
import scala.concurrent.duration.*
import scala.concurrent.Await

// Шардирование: три узла кластера в одной JVM (порты 2551–2553), сущность — счётчик в памяти.
// Десять счётчиков получают по 10, затем узел 3 штатно уходит из кластера. Его сущности поднимаются на оставшихся узлах —
// с нулём: состояние жило в памяти актора, персистентности нет. Сущности на остальных узлах сохраняют 10.
object Sharding:
  sealed trait Cmd extends Serializable
  final case class Add(n: Int) extends Cmd
  final case class Get(replyTo: ActorRef[Reply]) extends Cmd
  final case class Reply(count: Int, port: Int) extends Serializable

  val Key = EntityTypeKey[Cmd]("Counter")

  def counter(port: Int, n: Int): Behavior[Cmd] = Behaviors.receiveMessage {
    case Add(k)       => counter(port, n + k)
    case Get(replyTo) => replyTo ! Reply(n, port); Behaviors.same
  }

  def node(port: Int): ActorSystem[Nothing] =
    val config = ConfigFactory.parseString(s"""
      pekko.actor.provider = cluster
      pekko.actor.allow-java-serialization = on
      pekko.actor.warn-about-java-serializer-usage = off
      pekko.remote.artery.canonical.hostname = 127.0.0.1
      pekko.remote.artery.canonical.port = $port
      pekko.cluster.seed-nodes = ["pekko://shard@127.0.0.1:2551"]
      pekko.cluster.sharding.number-of-shards = 30
      pekko.cluster.jmx.enabled = off
      pekko.loglevel = WARNING
      pekko.coordinated-shutdown.exit-jvm = off
    """).withFallback(ConfigFactory.load())
    val sys = ActorSystem[Nothing](Behaviors.empty[Nothing], "shard", config)
    ClusterSharding(sys).init(Entity(Key)(_ => counter(port, 0)))
    sys

  def waitFor(cond: => Boolean, what: String): Unit =
    val deadline = System.nanoTime() + 60.seconds.toNanos
    while !cond do
      if System.nanoTime() > deadline then throw IllegalStateException("timeout: " + what)
      Thread.sleep(100)

  def main(args: Array[String]): Unit =
    val nodes = Seq(2551, 2552, 2553).map(node)
    val first = nodes.head
    try
      waitFor(Cluster(first).state.members.count(_.status == MemberStatus.Up) == 3, "three members up")
      given ActorSystem[Nothing] = first
      given Timeout = 10.seconds
      // Up у всех трёх ещё не значит, что их регионы зарегистрированы у координатора: иначе все шарды сядут на первый узел.
      def regions(): Int = Await.result(ClusterSharding(first).shardState.ask[ClusterShardingStats](GetClusterShardingStats(Key, 5.seconds, _)), 10.seconds).regions.size
      waitFor(regions() == 3, "three regions registered")
      val ids = ('a' to 'j').map(_.toString)
      def ref(id: String): EntityRef[Cmd] = ClusterSharding(first).entityRefFor(Key, id)
      def snapshot(): Map[String, Reply] = ids.map(id => id -> Await.result(ref(id).ask[Reply](Get(_)), 20.seconds)).toMap
      ids.foreach(id => (1 to 10).foreach(_ => ref(id) ! Add(1)))
      val before = snapshot()
      Cluster(nodes(2)).manager ! Leave(Cluster(nodes(2)).selfMember.address)
      Await.result(nodes(2).whenTerminated, 60.seconds)
      waitFor(Cluster(first).state.members.forall(_.address.port != Some(2553)), "node 3 removed")
      val after = snapshot()
      val moved = ids.filter(id => before(id).port == 2553)
      val stayed = ids.filterNot(moved.contains)
      def js(m: Map[String, Reply]) = ids.map(id => s""""$id":[${m(id).count},${m(id).port}]""").mkString("{", ",", "}")
      println(s"""{"probe":"sharding","entities":${ids.size},"moved":${moved.size},"moved_some":${moved.nonEmpty},""" +
        s""""before_all_10":${before.values.forall(_.count == 10)},"moved_reset_to_0":${moved.forall(id => after(id).count == 0 && after(id).port != 2553)},""" +
        s""""stayed_keep_10":${stayed.forall(id => after(id).count == 10 && after(id).port == before(id).port)},""" +
        s""""before":${js(before)},"after":${js(after)}}""")
    finally
      nodes.foreach(_.terminate())
      nodes.foreach(n => Await.result(n.whenTerminated, 60.seconds))
