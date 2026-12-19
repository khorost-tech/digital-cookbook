sealed interface Cmd permits Reserve, Pay, Ship {}
record Reserve() implements Cmd {}
record Pay(long cents) implements Cmd {}
record Ship(String code) implements Cmd {}

class JavaSealedSwitchExpr {
    // Ship не разобран: switch-выражение по sealed-иерархии.
    static String name(Cmd c) {
        return switch (c) {
            case Reserve r -> "reserve";
            case Pay p -> "pay";
        };
    }
}
