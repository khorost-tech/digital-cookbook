package stand;

import jakarta.persistence.*;

@Entity @Table(name = "doc")
public class Doc {
    @Id public Long id;
    public String title;
    public String body;
    // версия строки: UPDATE ... WHERE id = ? AND version = ?, ноль строк — OptimisticLockException
    @Version public int version;
}
