package stand;

import jakarta.persistence.*;
import java.util.List;

@Entity @Table(name = "author")
public class Author {
    @Id public Long id;
    public String name;
    public String bio;
    // @OneToMany по умолчанию LAZY: коллекция загружается при первом обращении
    @OneToMany(mappedBy = "author") public List<Book> books;
}
