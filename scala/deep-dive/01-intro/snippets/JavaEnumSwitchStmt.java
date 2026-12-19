enum State { CREATED, RESERVED, PAID, SHIPPED }

class JavaEnumSwitchStmt {
    // SHIPPED не разобран: классический switch-оператор по enum.
    static void name(State s) {
        switch (s) {
            case CREATED -> System.out.println("created");
            case RESERVED -> System.out.println("reserved");
            case PAID -> System.out.println("paid");
        }
    }
}
