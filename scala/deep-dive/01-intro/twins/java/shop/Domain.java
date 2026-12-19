package shop;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

// Близнец service/domain на Java 25: та же предметная область, те же правила, тот же JSON.
public final class Domain {
    private Domain() {}

    public enum OrderState {
        CREATED, RESERVED, PAID, SHIPPED, CANCELLED;

        String label() { return name().charAt(0) + name().substring(1).toLowerCase(); }
    }

    public record Line(String sku, int qty, long priceCents) {}

    public record Order(long id, String customer, List<Line> lines, OrderState state) {
        public long totalCents() {
            long total = 0;
            for (Line l : lines) total += l.qty() * l.priceCents();
            return total;
        }

        Order withState(OrderState s) { return new Order(id, customer, lines, s); }
    }

    public sealed interface Command permits Reserve, Pay, Ship, Cancel {}
    public record Reserve() implements Command {}
    public record Pay(long amountCents) implements Command {}
    public record Ship(String trackingCode) implements Command {}
    public record Cancel(String reason) implements Command {}

    public sealed interface Rejection permits WrongState, AmountMismatch, OutOfStock, Invalid {}
    public record WrongState(OrderState state, String command) implements Rejection {}
    public record AmountMismatch(long expected, long actual) implements Rejection {}
    public record OutOfStock(String sku, int wanted, int available) implements Rejection {}
    public record Invalid(String message) implements Rejection {}

    public sealed interface Result<T> permits Ok, Err {}
    public record Ok<T>(T value) implements Result<T> {}
    public record Err<T>(Rejection rejection) implements Result<T> {}

    public record Stock(Map<String, Integer> available) {
        Result<Stock> reserve(List<Line> lines) {
            Map<String, Integer> left = new HashMap<>(available);
            for (Line l : lines) {
                int have = left.getOrDefault(l.sku(), 0);
                if (have < l.qty()) return new Err<>(new OutOfStock(l.sku(), l.qty(), have));
                left.put(l.sku(), have - l.qty());
            }
            return new Ok<>(new Stock(Map.copyOf(left)));
        }

        Stock release(List<Line> lines) {
            Map<String, Integer> back = new HashMap<>(available);
            for (Line l : lines) back.merge(l.sku(), l.qty(), Integer::sum);
            return new Stock(Map.copyOf(back));
        }
    }

    public record State(Order order, Stock stock) {}

    public static Result<Order> validate(Order order) {
        if (order.customer().isBlank()) return new Err<>(new Invalid("customer is empty"));
        if (order.lines().isEmpty()) return new Err<>(new Invalid("order has no lines"));
        Optional<Line> bad = order.lines().stream().filter(l -> l.qty() <= 0 || l.priceCents() < 0).findFirst();
        return bad.<Result<Order>>map(l -> new Err<>(new Invalid("bad line " + l.sku()))).orElseGet(() -> new Ok<>(order));
    }

    public static Result<State> apply(Order order, Stock stock, Command command) {
        OrderState st = order.state();
        return switch (command) {
            case Reserve r when st == OrderState.CREATED -> switch (stock.reserve(order.lines())) {
                case Ok<Stock>(var s) -> new Ok<>(new State(order.withState(OrderState.RESERVED), s));
                case Err<Stock>(var rejection) -> new Err<>(rejection);
            };
            case Pay(long amount) when st == OrderState.RESERVED -> amount == order.totalCents()
                    ? new Ok<>(new State(order.withState(OrderState.PAID), stock))
                    : new Err<>(new AmountMismatch(order.totalCents(), amount));
            case Ship(String code) when st == OrderState.PAID -> code.isBlank()
                    ? new Err<>(new Invalid("tracking code is empty"))
                    : new Ok<>(new State(order.withState(OrderState.SHIPPED), stock));
            case Cancel c when st == OrderState.CREATED -> new Ok<>(new State(order.withState(OrderState.CANCELLED), stock));
            case Cancel c when st == OrderState.RESERVED || st == OrderState.PAID ->
                    new Ok<>(new State(order.withState(OrderState.CANCELLED), stock.release(order.lines())));
            default -> new Err<>(new WrongState(st, command.getClass().getSimpleName()));
        };
    }

    public static String describe(Rejection r) {
        return switch (r) {
            case WrongState(var state, var command) -> "command " + command + " is not allowed in state " + state.label();
            case AmountMismatch(var exp, var act) -> "expected " + exp + " cents, got " + act;
            case OutOfStock(var sku, var wanted, var has) -> sku + ": wanted " + wanted + ", available " + has;
            case Invalid(var message) -> message;
        };
    }

    public static String toJson(Order o) {
        List<String> lines = new ArrayList<>();
        for (Line l : o.lines())
            lines.add("{\"sku\":\"" + l.sku() + "\",\"qty\":" + l.qty() + ",\"priceCents\":" + l.priceCents() + "}");
        return "{\"id\":" + o.id() + ",\"customer\":\"" + o.customer() + "\",\"state\":\"" + o.state().label()
                + "\",\"totalCents\":" + o.totalCents() + ",\"lines\":[" + String.join(",", lines) + "]}";
    }

    public static final class Sample {
        private Sample() {}

        public static final Order ORDER = new Order(1, "alice",
                List.of(new Line("sku-1", 2, 1500), new Line("sku-2", 1, 4200)), OrderState.CREATED);
        public static final Stock STOCK = new Stock(Map.of("sku-1", 10, "sku-2", 5));

        // Один и тот же путь заказа во всех вариантах сервиса: резерв, оплата, отгрузка.
        public static Order walk() {
            Result<State> acc = new Ok<>(new State(ORDER, STOCK));
            for (Command c : List.of(new Reserve(), new Pay(ORDER.totalCents()), new Ship("TRK-1"))) {
                acc = switch (acc) {
                    case Ok<State>(var s) -> apply(s.order(), s.stock(), c);
                    case Err<State> e -> e;
                };
            }
            return switch (acc) {
                case Ok<State>(var s) -> s.order();
                case Err<State>(var r) -> throw new IllegalStateException(describe(r));
            };
        }
    }
}
