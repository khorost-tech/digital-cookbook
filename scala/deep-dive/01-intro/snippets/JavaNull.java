class JavaNull {
    // null там, где ждут строку: система типов Java это не различает.
    static int len() {
        String s = null;
        return s.length();
    }
}
