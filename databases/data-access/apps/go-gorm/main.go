// ORM в Go: GORM поверх pgx. Модели — структуры с тегами, связи — поля-срезы, загрузка связей — явная (Preload).
// Протокол стенда: перед сценарием и после него — запрос-маркер, по маркерам стенд считает запросы в логе PostgreSQL.
package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"sort"
	"strings"

	"github.com/jackc/pgx/v5/pgconn"
	"gorm.io/driver/postgres"
	"gorm.io/gorm"
	"gorm.io/gorm/logger"
)

const app = "go-gorm"

type Author struct {
	ID    int64
	Name  string
	Bio   string
	Books []Book
}

type Book struct {
	ID       int64
	AuthorID int64
	Title    string
}

type Tag struct {
	ID   int64
	Name string
}

func (Author) TableName() string { return "author" }
func (Book) TableName() string   { return "book" }
func (Tag) TableName() string    { return "tag" }

func mark(db *gorm.DB, edge, scenario string) {
	if err := db.Exec(fmt.Sprintf("SELECT 'da-mark %s %s %s'", edge, app, scenario)).Error; err != nil {
		panic(err)
	}
}

func emit(scenario string, data map[string]any) {
	data["scenario"] = scenario
	_ = json.NewEncoder(os.Stdout).Encode(data)
}

// digest — авторы с книгами в каноническом виде стенда: по id автора, книги по id
func digest(authors []Author) (string, int) {
	sort.Slice(authors, func(i, j int) bool { return authors[i].ID < authors[j].ID })
	var parts []string
	n := 0
	for _, a := range authors {
		sort.Slice(a.Books, func(i, j int) bool { return a.Books[i].ID < a.Books[j].ID })
		var bs []string
		for _, b := range a.Books {
			bs = append(bs, fmt.Sprintf("%d=%s", b.ID, b.Title))
		}
		n += len(a.Books)
		parts = append(parts, fmt.Sprintf("%d:%s:%s", a.ID, a.Name, strings.Join(bs, ",")))
	}
	return strings.Join(parts, ";"), n
}

func code(err error) string {
	var pg *pgconn.PgError
	if errors.As(err, &pg) {
		return pg.Code
	}
	return ""
}

// readAuthor — итоговые значения строки сырым запросом, мимо модели
func readAuthor(db *gorm.DB, id int) map[string]any {
	var name, bio string
	db.Raw("SELECT name, bio FROM author WHERE id = ?", id).Row().Scan(&name, &bio)
	return map[string]any{"name": name, "bio": bio}
}

func persisted(db *gorm.DB) int64 {
	var n int64
	db.Model(&Tag{}).Where("name <> 'dup'").Count(&n)
	return n
}

func reset(db *gorm.DB) {
	db.Exec("DELETE FROM tag")
	db.Exec("INSERT INTO tag (name) VALUES ('dup')")
}

func main() {
	db, err := gorm.Open(postgres.Open(os.Getenv("DSN")+" application_name="+app), &gorm.Config{Logger: logger.Discard})
	if err != nil {
		panic(err)
	}

	var n int64
	db.Model(&Book{}).Count(&n)
	mark(db, "begin", "probe")
	db.Model(&Author{}).Count(&n)
	db.Model(&Author{}).Count(&n)
	mark(db, "end", "probe")
	emit("probe", map[string]any{})

	// list — связи явно: Preload
	mark(db, "begin", "list")
	var authors []Author
	if err := db.Preload("Books").Order("id").Find(&authors).Error; err != nil {
		panic(err)
	}
	mark(db, "end", "list")
	d, total := digest(authors)
	emit("list", map[string]any{"authors": len(authors), "books_total": total, "digest": d})

	// naive — те же авторы без Preload: обращение к a.Books ленивой загрузки не вызывает
	mark(db, "begin", "naive")
	var plain []Author
	if err := db.Order("id").Find(&plain).Error; err != nil {
		panic(err)
	}
	_, total = digest(plain)
	mark(db, "end", "naive")
	emit("naive", map[string]any{"books_total": total})

	// update — загрузить, поменять одно поле, сохранить: Save
	mark(db, "begin", "update")
	var a Author
	db.First(&a, 1)
	a.Name = "renamed"
	if err := db.Save(&a).Error; err != nil {
		panic(err)
	}
	mark(db, "end", "update")
	emit("update", map[string]any{"after": readAuthor(db, 1)})
	db.Exec("UPDATE author SET name = 'author-1' WHERE id = 1")

	// update_column — точечная запись одного столбца: Model(...).Update("name", ...)
	mark(db, "begin", "update_column")
	if err := db.Model(&Author{ID: 1}).Update("name", "renamed").Error; err != nil {
		panic(err)
	}
	mark(db, "end", "update_column")
	emit("update_column", map[string]any{"after": readAuthor(db, 1)})
	db.Exec("UPDATE author SET name = 'author-1' WHERE id = 1")

	// lost_update — два писателя загрузили автора 2: первый меняет имя, второй — биографию, оба через Save
	var w1, w2 Author
	db.First(&w1, 2)
	db.First(&w2, 2)
	mark(db, "begin", "lost_update")
	w1.Name = "writer-a"
	db.Save(&w1)
	w2.Bio = "writer-b"
	db.Save(&w2)
	mark(db, "end", "lost_update")
	emit("lost_update", map[string]any{"after": readAuthor(db, 2)})
	db.Exec("UPDATE author SET name = 'author-2', bio = 'bio-2' WHERE id = 2")

	// version — версии строки в ядре GORM нет (только отдельный плагин optimisticlock)
	emit("version", map[string]any{"supported": false})

	// batch — Create со срезом, третья запись нарушает UNIQUE
	reset(db)
	mark(db, "begin", "batch")
	err = db.Create(&[]Tag{{Name: "t1"}, {Name: "t2"}, {Name: "dup"}}).Error
	mark(db, "end", "batch")
	emit("batch", map[string]any{"persisted": persisted(db), "error_code": code(err)})

	// batch_ok — тот же путь без дубликата: контроль успешной записи
	reset(db)
	mark(db, "begin", "batch_ok")
	err = db.Create(&[]Tag{{Name: "t1"}, {Name: "t2"}, {Name: "t3"}}).Error
	mark(db, "end", "batch_ok")
	emit("batch_ok", map[string]any{"persisted": persisted(db), "error_code": code(err)})

	// untyped — сырой запрос в map[string]any: цепочка GORM → database/sql → pgx stdlib
	row := map[string]any{}
	if err := db.Raw("SELECT big, amount FROM measure WHERE id = 1").Scan(&row).Error; err != nil {
		panic(err)
	}
	emit("untyped", map[string]any{"big_type": fmt.Sprintf("%T", row["big"]), "big_text": fmt.Sprint(row["big"]),
		"amount_type": fmt.Sprintf("%T", row["amount"])})
}
