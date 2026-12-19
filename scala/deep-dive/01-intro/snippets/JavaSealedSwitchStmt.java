sealed interface Cmd permits Reserve, Pay, Ship {}
record Reserve() implements Cmd {}
record Pay(long cents) implements Cmd {}
record Ship(String code) implements Cmd {}

class JavaSealedSwitchStmt {
    // Ship не разобран: switch-оператор с образцами (enhanced switch).
    static void name(Cmd c) {
        switch (c) {
            case Reserve r -> System.out.println("reserve");
            case Pay p -> System.out.println("pay");
        }
    }
}
