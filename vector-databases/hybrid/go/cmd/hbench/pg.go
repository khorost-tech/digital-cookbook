package main

import (
	"fmt"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/pgvector/pgvector-go"
)

// loadPG — таблица docs_<корпус>: номер строки, id BEIR, текст, tsvector по
// английской конфигурации (стемминг, стоп-слова), вектор. GIN по tsvector;
// ANN-индекса нет — векторный поиск точным перебором.
func loadPG(c *corpusData) map[string]any {
	conn := pg()
	defer conn.Close(ctx)
	t := table(c.name)
	var have int
	if conn.QueryRow(ctx, "SELECT count(*) FROM "+t).Scan(&have) == nil && have == len(c.ids) {
		return map[string]any{"rows": have, "loaded": false}
	}
	exec := func(sql string) {
		_, err := conn.Exec(ctx, sql)
		must(err)
	}
	exec("DROP TABLE IF EXISTS " + t)
	exec(fmt.Sprintf(`CREATE TABLE %s (id int PRIMARY KEY, did text NOT NULL, body text NOT NULL,
	    tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED, emb vector(384) NOT NULL)`, t))
	start := time.Now()
	_, err := conn.CopyFrom(ctx, pgx.Identifier{t}, []string{"id", "did", "body", "emb"},
		pgx.CopyFromSlice(len(c.ids), func(i int) ([]any, error) {
			return []any{int32(i), c.ids[i], c.texts[i], pgvector.NewVector(c.vecs[i])}, nil
		}))
	must(err)
	exec(fmt.Sprintf("CREATE INDEX %s_tsv ON %s USING gin (tsv)", t, t))
	exec("VACUUM ANALYZE " + t)
	return map[string]any{"rows": len(c.ids), "loaded": true, "load_s": round(time.Since(start).Seconds(), 1)}
}

// tsquery: слова запроса через ИЛИ — plainto_tsquery даёт И, и длинный запрос
// почти ничего не находит.
const tsq = "to_tsquery('english', replace(plainto_tsquery('english', $1)::text, ' & ', ' | '))"

func ftsSQL(corpus string, withScore bool) string {
	cols := "id"
	if withScore {
		cols = "id, ts_rank_cd(tsv, q)"
	}
	return fmt.Sprintf("SELECT %s FROM %s, %s q WHERE tsv @@ q ORDER BY ts_rank_cd(tsv, q) DESC, did LIMIT %d",
		cols, table(corpus), tsq, depth)
}

func vecSQL(corpus string, withScore bool) string {
	cols := "id"
	if withScore {
		cols = "id, -(emb <#> $1)" // скалярное произведение
	}
	return fmt.Sprintf("SELECT %s FROM %s ORDER BY emb <#> $1, did LIMIT %d", cols, table(corpus), depth)
}

// rrfSQL — RRF в одном запросе: два списка по 100 с местами, полное
// соединение, сумма 1/(60 + место); при равенстве — меньший id BEIR. Сумма —
// в float8, как в Go и Java: в numeric 1/124 округляется до 20 знаков, и
// 1/124 + 1/124 выходит чуть меньше 1/62 — равенство скоров ломается.
func rrfSQL(corpus string) string {
	t := table(corpus)
	return fmt.Sprintf(`WITH q AS (SELECT %s AS q),
	f AS (SELECT id, row_number() OVER (ORDER BY s DESC, did) AS r FROM
	      (SELECT id, did, ts_rank_cd(tsv, q.q) AS s FROM %s, q WHERE tsv @@ q.q ORDER BY s DESC, did LIMIT %d) x),
	v AS (SELECT id, row_number() OVER (ORDER BY d, did) AS r FROM
	      (SELECT id, did, emb <#> $2 AS d FROM %s ORDER BY d, did LIMIT %d) y)
	SELECT t.did FROM (SELECT coalesce(f.id, v.id) AS id,
	                          coalesce(1.0::float8 / (60 + f.r), 0) + coalesce(1.0::float8 / (60 + v.r), 0) AS s
	                   FROM f FULL JOIN v ON f.id = v.id) u JOIN %s t ON t.id = u.id
	ORDER BY u.s DESC, t.did LIMIT %d`, tsq, t, depth, t, depth, t, depth)
}

// weightedSQL — взвешенная сумма 0,5 / 0,5 скоров, нормированных min-max внутри
// своих top-100; документа нет в списке — его вклад 0.
func weightedSQL(corpus string) string {
	t := table(corpus)
	return fmt.Sprintf(`WITH q AS (SELECT %s AS q),
	f AS (SELECT id, ts_rank_cd(tsv, q.q) AS s FROM %s, q WHERE tsv @@ q.q ORDER BY s DESC, did LIMIT %d),
	v AS (SELECT id, -(emb <#> $2) AS s FROM %s ORDER BY emb <#> $2, did LIMIT %d),
	fn AS (SELECT id, (s - min(s) OVER ()) / nullif(max(s) OVER () - min(s) OVER (), 0) AS n FROM f),
	vn AS (SELECT id, (s - min(s) OVER ()) / nullif(max(s) OVER () - min(s) OVER (), 0) AS n FROM v)
	SELECT t.did FROM (SELECT coalesce(fn.id, vn.id) AS id,
	                          0.5 * coalesce(fn.n, 0) + 0.5 * coalesce(vn.n, 0) AS s
	                   FROM fn FULL JOIN vn ON fn.id = vn.id) u JOIN %s t ON t.id = u.id
	ORDER BY u.s DESC, t.did LIMIT %d`, tsq, t, depth, t, depth, t, depth)
}

func didsOf(conn *pgx.Conn, sql string, args ...any) []string {
	rows, err := conn.Query(ctx, sql, args...)
	must(err)
	var out []string
	for rows.Next() {
		var d string
		must(rows.Scan(&d))
		out = append(out, d)
	}
	must(rows.Err())
	return out
}

func runPG(c *corpusData, method string) map[string][]string {
	conn := pg()
	defer conn.Close(ctx)
	t := table(c.name)
	out := map[string][]string{}
	for i, q := range c.qids {
		v := pgvector.NewVector(c.qvecs[i])
		switch method {
		case "pg-fts":
			out[q] = didsOf(conn, fmt.Sprintf("SELECT did FROM %s, %s q WHERE tsv @@ q ORDER BY ts_rank_cd(tsv, q) DESC, did LIMIT %d",
				t, tsq, depth), c.qtexts[i])
		case "pg-fts-n1", "pg-fts-n2":
			// нормировка длины документа: 1 — делить на 1 + log(длина), 2 — на длину
			out[q] = didsOf(conn, fmt.Sprintf("SELECT did FROM %s, %s q WHERE tsv @@ q ORDER BY ts_rank_cd(tsv, q, %s) DESC, did LIMIT %d",
				t, tsq, method[len(method)-1:], depth), c.qtexts[i])
		case "pg-vector":
			out[q] = didsOf(conn, fmt.Sprintf("SELECT did FROM %s ORDER BY emb <#> $1, did LIMIT %d", t, depth), v)
		case "pg-rrf":
			out[q] = didsOf(conn, rrfSQL(c.name), c.qtexts[i], v)
		case "pg-weighted":
			out[q] = didsOf(conn, weightedSQL(c.name), c.qtexts[i], v)
		default:
			must(fmt.Errorf("метод %q", method))
		}
	}
	return out
}

func runMethod(c *corpusData, method string) map[string][]string {
	if len(method) > 3 && method[:3] == "pg-" {
		return runPG(c, method)
	}
	return runWeaviate(c, method)
}
