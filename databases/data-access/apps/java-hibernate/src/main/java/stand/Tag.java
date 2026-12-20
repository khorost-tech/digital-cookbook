package stand;

import jakarta.persistence.*;

@Entity @Table(name = "tag")
public class Tag {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY) public Long id;
    public String name;
    public Tag() {}
    public Tag(String name) { this.name = name; }
}
