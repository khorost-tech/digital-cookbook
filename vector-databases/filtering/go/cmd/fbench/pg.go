package main

import (
	"fmt"
	"strings"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/pgvector/pgvector-go"
	pgxvec "github.com/pgvector/pgvector-go/pgx"

	"vdb/filtering/vec"
)

const dsn = "postgres://postgres:pg@pg:5432/vdb"

func pgConn() *pgx.Conn {
	c, err := pgx.Connect(ctx, dsn)
	must(err)
	_, err = c.Exec(ctx, "CREATE EXTENSION IF NOT EXISTS vector")
	must(err)
	must(pgxvec.RegisterTypes(ctx, c))
	return c
}

func pexec(c *pgx.Conn, sql string, args ...any) {
	_, err := c.Exec(ctx, sql, args...)
	must(err)
}

func pids(c *pgx.Conn, sql string, args ...any) []int32 {
	rows, err := c.Query(ctx, sql, args...)
	must(err)
	var out []int32
	for rows.Next() {
		var id int32
		must(rows.Scan(&id))
		out = append(out, id)
	}
	must(rows.Err())
	return out
}

// loadPG — таблица docs(id, topic, emb). Без -tenants — общий HNSW; с
// -tenants — частичный HNSW на каждую тему (WHERE topic = t) и без общего.
func loadPG(d *data, tenants bool) map[string]any {
	c := pgConn()
	defer c.Close(ctx)
	pexec(c, "DROP TABLE IF EXISTS docs")
	pexec(c, "CREATE TABLE docs (id int PRIMARY KEY, topic int NOT NULL, emb vector(384) NOT NULL)")
	_, err := c.CopyFrom(ctx, pgx.Identifier{"docs"}, []string{"id", "topic", "emb"},
		pgx.CopyFromSlice(len(d.corpus), func(i int) ([]any, error) {
			return []any{int32(i), int32(d.docTopic[i]), pgvector.NewVector(d.corpus[i])}, nil
		}))
	must(err)
	pexec(c, "SET maintenance_work_mem = '2GB'")
	t := time.Now()
	if tenants {
		for topic := 0; topic < nTopics; topic++ {
			pexec(c, fmt.Sprintf("CREATE INDEX docs_t%d ON docs USING hnsw (emb vector_ip_ops) WITH (m = 16, ef_construction = 200) WHERE topic = %d", topic, topic))
		}
	} else {
		pexec(c, "CREATE INDEX docs_hnsw ON docs USING hnsw (emb vector_ip_ops) WITH (m = 16, ef_construction = 200)")
		pexec(c, "CREATE INDEX docs_topic ON docs (topic)")
	}
	build := time.Since(t)
	pexec(c, "VACUUM ANALYZE docs")
	return map[string]any{"cmd": "load", "engine": "pg", "tenants": tenants, "rows": len(d.corpus),
		"build_s": round(build.Seconds(), 1)}
}

func pgSession(c *pgx.Conn) {
	pexec(c, "SET hnsw.ef_search = 40")
	pexec(c, "SET hnsw.iterative_scan = relaxed_order")
	pexec(c, "SET plan_cache_mode = force_custom_plan") // урок статьи про pgvector
}

// searchPG — фильтр по теме. С -tenants тема — литерал в тексте запроса:
// частичный индекс подходит, только если планировщик видит значение.
func searchPG(d *data, mode string, tenants bool, truth [][]int32) (point, string) {
	c := pgConn()
	defer c.Close(ctx)
	pgSession(c)
	q := func(i int) (string, []any) {
		v := pgvector.NewVector(d.queries[d.rows[i]])
		if tenants {
			return fmt.Sprintf("SELECT id FROM docs WHERE topic = %d ORDER BY emb <#> $1 LIMIT 10", target(d, i, mode)), []any{v}
		}
		return "SELECT id FROM docs WHERE topic = $2 ORDER BY emb <#> $1 LIMIT 10", []any{v, target(d, i, mode)}
	}
	p := measure(truth, func(i int) []int32 { s, a := q(i); return pids(c, s, a...) })
	s, a := q(0)
	return p, explain(c, s, a...)
}

func explain(c *pgx.Conn, sql string, args ...any) string {
	rows, err := c.Query(ctx, "EXPLAIN (COSTS OFF) "+sql, args...)
	must(err)
	var parts []string
	for rows.Next() {
		var l string
		must(rows.Scan(&l))
		l = strings.TrimSpace(strings.TrimPrefix(strings.TrimSpace(l), "->"))
		for _, skip := range []string{"Order By", "Filter", "Sort Key", "Index Cond", "Recheck Cond"} {
			if strings.HasPrefix(l, skip) {
				l = ""
			}
		}
		if l != "" {
			parts = append(parts, l)
		}
	}
	return strings.Join(parts, " → ")
}

// churnPG — удалить 30%, VACUUM, REINDEX, вернуть удалённые: recall и время
// без фильтра на каждом шаге против точного перебора по тому, что осталось.
func churnPG(d *data) map[string]any {
	c := pgConn()
	defer c.Close(ctx)
	pgSession(c)
	pexec(c, "SET hnsw.iterative_scan = off")
	del := deletedSet(len(d.corpus))
	dead := make([]bool, len(d.corpus))
	for _, i := range del {
		dead[i] = true
	}
	all := func(int) bool { return true }
	alive := func(i int) bool { return !dead[i] }
	truth := func(f func(int) bool) [][]int32 {
		out := make([][]int32, nq)
		for i, r := range d.rows {
			if f == nil {
				out[i] = d.gtIDs[i][:k]
			} else {
				out[i] = truthAlive(d, d.queries[r], f)
			}
		}
		return out
	}
	search := func(t [][]int32) point {
		return measure(t, func(i int) []int32 {
			return pids(c, "SELECT id FROM docs ORDER BY emb <#> $1 LIMIT 10", pgvector.NewVector(d.queries[d.rows[i]]))
		})
	}
	size := func() int64 {
		var b int64
		must(c.QueryRow(ctx, "SELECT pg_relation_size('docs_hnsw')").Scan(&b))
		return b
	}
	_ = all
	steps := map[string]any{}
	full := truth(nil)
	steps["before"] = map[string]any{"point": search(full), "index_bytes": size()}
	ids := make([]int32, len(del))
	for i, x := range del {
		ids[i] = int32(x)
	}
	t := time.Now()
	pexec(c, "DELETE FROM docs WHERE id = ANY($1)", ids)
	steps["deleted"] = map[string]any{"rows": len(del), "s": round(time.Since(t).Seconds(), 1)}
	rest := truth(alive)
	steps["after_delete"] = map[string]any{"point": search(rest), "index_bytes": size()}
	t = time.Now()
	pexec(c, "VACUUM docs")
	steps["after_vacuum"] = map[string]any{"point": search(rest), "index_bytes": size(), "vacuum_s": round(time.Since(t).Seconds(), 1)}
	pexec(c, "SET maintenance_work_mem = '2GB'")
	t = time.Now()
	pexec(c, "REINDEX INDEX docs_hnsw")
	steps["after_reindex"] = map[string]any{"point": search(rest), "index_bytes": size(), "reindex_s": round(time.Since(t).Seconds(), 1)}
	_, err := c.CopyFrom(ctx, pgx.Identifier{"docs"}, []string{"id", "topic", "emb"},
		pgx.CopyFromSlice(len(del), func(j int) ([]any, error) {
			i := del[j]
			return []any{int32(i), int32(d.docTopic[i]), pgvector.NewVector(d.corpus[i])}, nil
		}))
	must(err)
	steps["after_reinsert"] = map[string]any{"point": search(full), "index_bytes": size()}
	return map[string]any{"cmd": "churn", "engine": "pg", "steps": steps}
}

var _ = vec.Dim
