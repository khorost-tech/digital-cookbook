import shop.Line;
import shop.foundations.Typed;

// Из Java ограничения private[Typed] не действуют: в байткоде конструктор и to публичны,
// и фактическое состояние можно задать любым.
class JavaForge {
    @SuppressWarnings("unchecked")
    static Typed.Order<Typed.Paid> forged() {
        scala.collection.immutable.List<Line> none = (scala.collection.immutable.List<Line>) (Object) scala.collection.immutable.Nil$.MODULE$;
        return new Typed.Order<Typed.Paid>(1L, "alice", none, shop.OrderState.valueOf("Paid"));
    }

    static Typed.Order<Typed.Paid> promote(Typed.Order<Typed.Created> created) {
        return created.<Typed.Paid>to(shop.OrderState.valueOf("Paid"));
    }
}
