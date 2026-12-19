enum State { CREATED, RESERVED, PAID, SHIPPED }

class JavaEnumSwitchExpr {
    // SHIPPED не разобран: switch-выражение по enum.
    static String name(State s) {
        return switch (s) {
            case CREATED -> "created";
            case RESERVED -> "reserved";
            case PAID -> "paid";
        };
    }
}
