// Сырой SQL в Go: pgx v5 и пул pgxpool. Запросы — строками, результат — Scan в переменные.
// Протокол стенда: перед сценарием и после него — запрос-маркер, по маркерам стенд считает запросы в логе PostgreSQL.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"sort"
	"strings"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgxpool"
)

const app = "go-pgx"

var ctx = context.Background()

func mark(db *pgxpool.Pool, edge, scenario string) {
	if _, err := db.Exec(ctx, fmt.Sprintf("SELECT 'da-mark %s %s %s'", edge, app, scenario)); err != nil {
		panic(err)
	}
}

func emit(scenario string, data map[string]any) {
	data["scenario"] = scenario
	_ = json.NewEncoder(os.Stdout).Encode(data)
}

type book struct {
	id    int64
	title string
}

type author struct {
	name  string
	books []book
}

// digest — авторы с книгами в одном каноническом виде для всех приложений стенда: по id автора, не по имени
func digest(authors map[int64]*author) (string, int) {
	var parts []string
	n := 0
	for id, a := range authors {
		sort.Slice(a.books, func(i, j int) bool { return a.books[i].id < a.books[j].id })
		var bs []string
		for _, b := range a.books {
			bs = append(bs, fmt.Sprintf("%d=%s", b.id, b.title))
		}
		n += len(a.books)
		parts = append(parts, fmt.Sprintf("%d:%s:%s", id, a.name, strings.Join(bs, ",")))
	}
	sort.Slice(parts, func(i, j int) bool { return lessByID(parts[i], parts[j]) })
	return strings.Join(parts, ";"), n
}

func lessByID(a, b string) bool {
	var x, y int64
	fmt.Sscanf(a, "%d", &x)
	fmt.Sscanf(b, "%d", &y)
	return x < y
}

func code(err error) string {
	var pg *pgconn.PgError
	if errors.As(err, &pg) {
		return pg.Code
	}
	return ""
}

func count(db *pgxpool.Pool, sql string) int {
	var n int
	if err := db.QueryRow(ctx, sql).Scan(&n); err != nil {
		panic(err)
	}
	return n
}

// reset — перед сценарием записи: в таблице только 'dup'
func reset(db *pgxpool.Pool) {
	_, _ = db.Exec(ctx, "DELETE FROM tag")
	_, _ = db.Exec(ctx, "INSERT INTO tag (name) VALUES ('dup')")
}

func main() {
	db, err := pgxpool.New(ctx, os.Getenv("DSN")+" application_name="+app)
	if err != nil {
		panic(err)
	}
	defer db.Close()

	// probe — контроль счётчика: прогрев вне маркеров не считается, внутри ровно два запроса
	count(db, "SELECT count(*) FROM book")
	mark(db, "begin", "probe")
	count(db, "SELECT count(*) FROM author")
	count(db, "SELECT count(*) FROM author")
	mark(db, "end", "probe")
	emit("probe", map[string]any{})

	// list — авторы с книгами: один LEFT JOIN (автор без книг тоже нужен), сборка в коде по id автора
	mark(db, "begin", "list")
	rows, err := db.Query(ctx, "SELECT a.id, a.name, b.id, b.title FROM author a LEFT JOIN book b ON b.author_id = a.id ORDER BY a.id, b.id")
	if err != nil {
		panic(err)
	}
	authors := map[int64]*author{}
	for rows.Next() {
		var aid int64
		var name string
		var bid *int64
		var title *string
		if err := rows.Scan(&aid, &name, &bid, &title); err != nil {
			panic(err)
		}
		if authors[aid] == nil {
			authors[aid] = &author{name: name}
		}
		if bid != nil {
			authors[aid].books = append(authors[aid].books, book{*bid, *title})
		}
	}
	rows.Close()
	mark(db, "end", "list")
	d, total := digest(authors)
	emit("list", map[string]any{"authors": len(authors), "books_total": total, "digest": d})

	// batch — три вставки подряд без явной транзакции (autocommit), третья нарушает UNIQUE
	insertEach := func(names ...string) string {
		for _, name := range names {
			if _, err := db.Exec(ctx, "INSERT INTO tag (name) VALUES ($1)", name); err != nil {
				return code(err)
			}
		}
		return ""
	}
	reset(db)
	mark(db, "begin", "batch")
	c := insertEach("t1", "t2", "dup")
	mark(db, "end", "batch")
	emit("batch", map[string]any{"persisted": count(db, "SELECT count(*) FROM tag WHERE name <> 'dup'"), "error_code": c})

	// batch_ok — тот же путь без дубликата: контроль успешной записи
	reset(db)
	mark(db, "begin", "batch_ok")
	c = insertEach("t1", "t2", "t3")
	mark(db, "end", "batch_ok")
	emit("batch_ok", map[string]any{"persisted": count(db, "SELECT count(*) FROM tag WHERE name <> 'dup'"), "error_code": c})

	// batch_tx — те же три вставки в явной транзакции
	reset(db)
	mark(db, "begin", "batch_tx")
	c = ""
	if err := pgx.BeginFunc(ctx, db, func(tx pgx.Tx) error {
		for _, name := range []string{"t1", "t2", "dup"} {
			if _, err := tx.Exec(ctx, "INSERT INTO tag (name) VALUES ($1)", name); err != nil {
				return err
			}
		}
		return nil
	}); err != nil {
		c = code(err)
	}
	mark(db, "end", "batch_tx")
	emit("batch_tx", map[string]any{"persisted": count(db, "SELECT count(*) FROM tag WHERE name <> 'dup'"), "error_code": c})

	// batch_multirow — один многострочный INSERT без явной транзакции
	reset(db)
	mark(db, "begin", "batch_multirow")
	c = ""
	if _, err := db.Exec(ctx, "INSERT INTO tag (name) VALUES ($1), ($2), ($3)", "t1", "t2", "dup"); err != nil {
		c = code(err)
	}
	mark(db, "end", "batch_multirow")
	emit("batch_multirow", map[string]any{"persisted": count(db, "SELECT count(*) FROM tag WHERE name <> 'dup'"), "error_code": c})

	// batch_foreign_begin — контроль разбора журнала: служебное соединение открывает BEGIN, а многострочный INSERT
	// идёт другим соединением пула в autocommit; явного блока у соединения записи нет
	reset(db)
	mark(db, "begin", "batch_foreign_begin")
	foreign, err := db.Begin(ctx) // BEGIN служебного соединения — внутри окна сценария
	if err != nil {
		panic(err)
	}
	_, err = db.Exec(ctx, "INSERT INTO tag (name) VALUES ($1), ($2), ($3)", "t1", "t2", "dup")
	mark(db, "end", "batch_foreign_begin")
	_ = foreign.Rollback(ctx)
	emit("batch_foreign_begin", map[string]any{"persisted": count(db, "SELECT count(*) FROM tag WHERE name <> 'dup'"), "error_code": code(err)})

	// batch_tx_before_marker — контроль разбора журнала: блок открыт соединением записи до начального маркера
	reset(db)
	early, err := db.Begin(ctx) // BEGIN соединения записи — до начального маркера
	if err != nil {
		panic(err)
	}
	mark(db, "begin", "batch_tx_before_marker")
	c = ""
	for _, name := range []string{"t1", "t2", "dup"} {
		if _, err := early.Exec(ctx, "INSERT INTO tag (name) VALUES ($1)", name); err != nil {
			c = code(err)
			break
		}
	}
	mark(db, "end", "batch_tx_before_marker")
	_ = early.Rollback(ctx)
	emit("batch_tx_before_marker", map[string]any{"persisted": count(db, "SELECT count(*) FROM tag WHERE name <> 'dup'"), "error_code": c})

	// untyped — что приходит, если тип не указан: Values() отдаёт значения по выбору драйвера
	r, err := db.Query(ctx, "SELECT big, amount FROM measure WHERE id = 1")
	if err != nil {
		panic(err)
	}
	r.Next()
	vals, err := r.Values()
	if err != nil {
		panic(err)
	}
	r.Close()
	emit("untyped", map[string]any{"big_type": fmt.Sprintf("%T", vals[0]), "big_text": fmt.Sprint(vals[0]),
		"amount_type": fmt.Sprintf("%T", vals[1])})
}
