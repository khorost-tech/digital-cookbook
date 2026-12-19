sealed interface Cmd permits Reserve, Pay, Ship {}
record Reserve() implements Cmd {}
record Pay(long cents) implements Cmd {}
record Ship(String code) implements Cmd {}
enum State { CREATED, RESERVED, PAID, SHIPPED }

class JavaComplete {
    // Контроль: всё разобрано.
    static String name(Cmd c) {
        return switch (c) {
            case Reserve r -> "reserve";
            case Pay p -> "pay";
            case Ship s -> "ship";
        };
    }

    static String name(State s) {
        return switch (s) {
            case CREATED -> "created";
            case RESERVED -> "reserved";
            case PAID -> "paid";
            case SHIPPED -> "shipped";
        };
    }
}
