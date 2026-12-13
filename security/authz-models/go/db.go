package main

// Точки применения решения и изоляция арендаторов на PostgreSQL.
// notes_plain — таблица без RLS (защита только в коде), notes — с политикой
// по арендатору из настройки сессии app.tenant.

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

const pass = "local-fixture-only"

var setupSQL = []string{
	`CREATE ROLE notes_owner LOGIN PASSWORD '` + pass + `'`,
	`CREATE ROLE app LOGIN PASSWORD '` + pass + `'`,
	`CREATE ROLE reporting LOGIN BYPASSRLS PASSWORD '` + pass + `'`,
	`CREATE TABLE notes (id text PRIMARY KEY, tenant text NOT NULL, owner text NOT NULL, dept text NOT NULL)`,
	`CREATE TABLE notes_plain (LIKE notes INCLUDING ALL)`,
	`ALTER TABLE notes OWNER TO notes_owner`,
	`ALTER TABLE notes_plain OWNER TO notes_owner`,
	`GRANT SELECT ON notes, notes_plain TO app, reporting`,
	`GRANT INSERT ON notes TO app`,
	`ALTER TABLE notes ENABLE ROW LEVEL SECURITY`,
	// без второго аргумента true current_setting падала бы при отсутствии настройки;
	// с ним — NULL, и сравнение с NULL не пропускает ни одной строки
	`CREATE POLICY tenant_isolation ON notes USING (tenant = current_setting('app.tenant', true))`,
}

// connect — соединение от имени role к той же базе, что в DATABASE_URL.
func connect(ctx context.Context, role string) *pgx.Conn {
	c, err := pgx.Connect(ctx, dsn(role))
	must(err)
	return c
}

func dsn(role string) string {
	u, err := url.Parse(os.Getenv("DATABASE_URL"))
	must(err)
	if role != "" {
		u.User = url.UserPassword(role, pass)
	}
	return u.String()
}

func count(ctx context.Context, q interface {
	QueryRow(context.Context, string, ...any) pgx.Row
}, sql string, args ...any) int {
	var n int
	must(q.QueryRow(ctx, sql, args...).Scan(&n))
	return n
}

func setup(ctx context.Context) {
	su := connect(ctx, "")
	defer su.Close(ctx)
	for _, s := range setupSQL {
		_, err := su.Exec(ctx, s)
		must(err)
	}
	for _, id := range sortedKeys(notes) {
		n := notes[id]
		for _, t := range []string{"notes", "notes_plain"} {
			_, err := su.Exec(ctx, "INSERT INTO "+t+" VALUES ($1, $2, $3, $4)", n.ID, n.Tenant, n.Owner, n.Dept)
			must(err)
		}
	}
}

// --- точки применения ---

type row struct{ ID, Tenant, Owner string }

// server — сервис заметок. mode: handler (проверка только в обработчиках),
// middleware (плюс роль на маршрут), rls (плюс RLS в базе).
func server(ctx context.Context, mode string) http.Handler {
	mux := http.NewServeMux()
	query := func(user User, sql string, args ...any) []row {
		c := connect(ctx, "app")
		defer c.Close(ctx)
		tx, err := c.Begin(ctx)
		must(err)
		defer tx.Rollback(ctx)
		if mode == "rls" {
			_, err := tx.Exec(ctx, "SELECT set_config('app.tenant', $1, true)", user.Tenant)
			must(err)
		}
		rs, err := tx.Query(ctx, sql, args...)
		must(err)
		out, err := pgx.CollectRows(rs, pgx.RowToStructByPos[row])
		must(err)
		return out
	}
	table := "notes_plain"
	if mode == "rls" {
		table = "notes"
	}
	// объектный маршрут — с проверкой в обработчике
	mux.HandleFunc("GET /notes/{id}", func(w http.ResponseWriter, r *http.Request) {
		u := users[r.Header.Get("X-User")]
		rs := query(u, "SELECT id, tenant, owner FROM "+table+" WHERE id = $1", r.PathValue("id"))
		if len(rs) == 0 || !abac(Request{Subject: u.ID, Action: "read", Note: rs[0].ID, Hour: 12}) {
			w.WriteHeader(http.StatusNotFound)
			return
		}
		json.NewEncoder(w).Encode(rs[0])
	})
	// экспорт — проверку в обработчике забыли
	mux.HandleFunc("GET /export", func(w http.ResponseWriter, r *http.Request) {
		u := users[r.Header.Get("X-User")]
		json.NewEncoder(w).Encode(query(u, "SELECT id, tenant, owner FROM "+table+" ORDER BY id"))
	})
	if mode == "handler" {
		return mux
	}
	// middleware: роль на маршрут (функциональный уровень), объекты не видит
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		u := users[r.Header.Get("X-User")]
		if r.URL.Path == "/export" && u.Role != "editor" && u.Role != "admin" {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		mux.ServeHTTP(w, r)
	})
}

func call(h http.Handler, user, path string) (int, []row) {
	req := httptest.NewRequest("GET", path, nil)
	req.Header.Set("X-User", user)
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	var rs []row
	if rec.Code == 200 && path == "/export" {
		must(json.Unmarshal(rec.Body.Bytes(), &rs))
	}
	return rec.Code, rs
}

func exportStats(user string, rs []row) (foreignTenant, sameTenantNotOwn int) {
	u := users[user]
	for _, r := range rs {
		switch {
		case r.Tenant != u.Tenant:
			foreignTenant++
		case r.Owner != u.ID:
			sameTenantNotOwn++
		}
	}
	return
}

func enforcementAxis(ctx context.Context) (map[string]any, map[string]any) {
	h := server(ctx, "handler")
	ownCode, _ := call(h, "alice", "/notes/n1")
	foreignCode, _ := call(h, "alice", "/notes/n4")
	_, rs := call(h, "alice", "/export")
	hf, _ := exportStats("alice", rs)

	m := server(ctx, "middleware")
	_, mrs := call(m, "alice", "/export")
	mf, _ := exportStats("alice", mrs)
	noRole, _ := call(m, "dave", "/export")

	r := server(ctx, "rls")
	_, rrs := call(r, "alice", "/export")
	rf, rn := exportStats("alice", rrs)

	controls := map[string]any{"own": ownCode, "foreign_tenant": foreignCode}
	return controls, map[string]any{
		"handler_only": map[string]any{"rows": len(rs), "foreign_tenant": hf},
		"middleware":   map[string]any{"editor_rows": len(mrs), "editor_foreign_tenant": mf, "no_role_status": noRole},
		"rls":          map[string]any{"rows": len(rrs), "foreign_tenant": rf, "same_tenant_not_own": rn},
	}
}

// --- арендаторы ---

func tenancyAxis(ctx context.Context) map[string]any {
	su := connect(ctx, "")
	defer su.Close(ctx)
	asTenant := func(role, tenant string) int {
		c := connect(ctx, role)
		defer c.Close(ctx)
		if tenant != "" {
			_, err := c.Exec(ctx, "SELECT set_config('app.tenant', $1, false)", tenant)
			must(err)
		}
		return count(ctx, c, "SELECT count(*) FROM notes")
	}
	res := map[string]any{}
	// владелец таблицы политике не подчиняется, пока нет FORCE
	res["owner_no_force"] = asTenant("notes_owner", "t1")
	_, err := su.Exec(ctx, "ALTER TABLE notes FORCE ROW LEVEL SECURITY")
	must(err)
	res["owner_force"] = asTenant("notes_owner", "t1")
	res["app_role"] = asTenant("app", "t1")
	res["missing_setting"] = asTenant("app", "")
	res["bypassrls_role"] = asTenant("reporting", "")

	// пул на одно соединение: второй запрос забыл поставить арендатора
	leak := func(local bool) int {
		cfg, err := pgxpool.ParseConfig(dsn("app"))
		must(err)
		cfg.MaxConns, cfg.MinConns = 1, 1
		p, err := pgxpool.NewWithConfig(ctx, cfg)
		must(err)
		defer p.Close()
		tx, err := p.Begin(ctx) // запрос пользователя t1
		must(err)
		_, err = tx.Exec(ctx, "SELECT set_config('app.tenant', 't1', $1)", local)
		must(err)
		if got := count(ctx, tx, "SELECT count(*) FROM notes"); got != 3 {
			panic(fmt.Sprintf("первый запрос видит %d строк", got))
		}
		must(tx.Commit(ctx))
		return count(ctx, p, "SELECT count(*) FROM notes") // следующий запрос, арендатор не выставлен
	}
	res["session_set_leak"] = leak(false)
	res["local_set_leak"] = leak(true)

	// запись: политика без WITH CHECK проверяет новые строки тем же USING —
	// строку чужого арендатора вставить нельзя; транзакция откатывается в обоих случаях
	insert := func(tenant string) bool {
		c := connect(ctx, "app")
		defer c.Close(ctx)
		tx, err := c.Begin(ctx)
		must(err)
		defer tx.Rollback(ctx)
		_, err = tx.Exec(ctx, "SELECT set_config('app.tenant', 't1', true)")
		must(err)
		_, err = tx.Exec(ctx, "INSERT INTO notes VALUES ('x', $1, 'alice', 'sales')", tenant)
		return err == nil
	}
	res["write_own_allowed"] = insert("t1")
	res["write_foreign_rejected"] = !insert("t2")
	return res
}

func leastPrivilege(ctx context.Context) (map[string]any, bool) {
	su := connect(ctx, "")
	defer su.Close(ctx)
	var super, bypass, owns, rls bool
	must(su.QueryRow(ctx, "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'app'").Scan(&super, &bypass))
	must(su.QueryRow(ctx, "SELECT EXISTS (SELECT 1 FROM pg_tables WHERE tableowner = 'app')").Scan(&owns))
	must(su.QueryRow(ctx, "SELECT relrowsecurity FROM pg_class WHERE relname = 'notes'").Scan(&rls))
	return map[string]any{"superuser": super, "bypassrls": bypass, "owns_table": owns}, rls
}
