package stand;

import jakarta.persistence.*;

@Entity @Table(name = "book")
public class Book {
    @Id public Long id;
    @ManyToOne @JoinColumn(name = "author_id") public Author author;
    public String title;
}
