package main

import (
	"fmt"
	"math/rand"
	"path/filepath"
	"sort"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/pgvector/pgvector-go"
	pgxvec "github.com/pgvector/pgvector-go/pgx"

	"vdb/operations/vec"
)

func pgConn(db string) *pgx.Conn {
	c, err := pgx.Connect(ctx, "postgres://postgres:pg@pg:5432/"+db)
	must(err)
	_, err = c.Exec(ctx, "CREATE EXTENSION IF NOT EXISTS vector")
	must(err)
	must(pgxvec.RegisterTypes(ctx, c))
	_, err = c.Exec(ctx, "SET hnsw.ef_search = 40")
	must(err)
	return c
}

func pexec(c *pgx.Conn, sql string, args ...any) {
	_, err := c.Exec(ctx, sql, args...)
	must(err)
}

func pids(c *pgx.Conn, sql string, args ...any) ([]int32, error) {
	rows, err := c.Query(ctx, sql, args...)
	if err != nil {
		return nil, err
	}
	var out []int32
	for rows.Next() {
		var id int32
		if err := rows.Scan(&id); err != nil {
			return nil, err
		}
		out = append(out, id)
	}
	return out, rows.Err()
}

const searchSQL = "SELECT id FROM docs ORDER BY emb <#> $1 LIMIT 10"

func ipIndexSQL() string {
	return "CREATE INDEX docs_hnsw ON docs USING hnsw (emb vector_ip_ops) WITH (m = 16, ef_construction = 200)"
}

func loadPG(d *data, db string) map[string]any {
	if db != "vdb" {
		c := pgConn("vdb")
		pexec(c, "DROP DATABASE IF EXISTS "+db)
		pexec(c, "CREATE DATABASE "+db)
		c.Close(ctx)
	}
	c := pgConn(db)
	defer c.Close(ctx)
	pexec(c, "DROP TABLE IF EXISTS docs")
	pexec(c, "CREATE TABLE docs (id int PRIMARY KEY, emb vector(384) NOT NULL)")
	_, err := c.CopyFrom(ctx, pgx.Identifier{"docs"}, []string{"id", "emb"},
		pgx.CopyFromSlice(len(d.corpus), func(i int) ([]any, error) { return []any{int32(i), pgvector.NewVector(d.corpus[i])}, nil }))
	must(err)
	pexec(c, "SET maintenance_work_mem = '2GB'")
	t := time.Now()
	pexec(c, ipIndexSQL())
	b := time.Since(t)
	pexec(c, "VACUUM ANALYZE docs")
	return map[string]any{"cmd": "load", "engine": "pg", "db": db, "rows": len(d.corpus), "build_s": round(b.Seconds(), 1)}
}

func searchPG(d *data, db string) point {
	c := pgConn(db)
	defer c.Close(ctx)
	return measure(nq, func(i int) []int32 { return d.gt[i][:k] }, func(i int) []int32 {
		ids, err := pids(c, searchSQL, pgvector.NewVector(d.q(i)))
		must(err)
		return ids
	})
}

// rebuildPG — REINDEX [CONCURRENTLY] под потоком запросов с другого соединения.
func rebuildPG(d *data, mode string) map[string]any {
	qc := pgConn("vdb")
	defer qc.Close(ctx)
	oc := pgConn("vdb")
	defer oc.Close(ctx)
	pexec(oc, "SET maintenance_work_mem = '2GB'")
	base := searchPG(d, "vdb")
	sql := "REINDEX INDEX docs_hnsw"
	if mode == "concurrently" {
		sql = "REINDEX INDEX CONCURRENTLY docs_hnsw"
	}
	f := flow(func(i int) error {
		_, err := pids(qc, searchSQL, pgvector.NewVector(d.q(i)))
		return err
	}, func() { pexec(oc, sql) })
	after := searchPG(d, "vdb")
	return map[string]any{"cmd": "rebuild", "engine": "pg", "mode": mode, "sql": sql, "before": base, "flow": f, "after": after}
}

// monitor — контрольный набор (первые 100 запросов) и три регрессии.
func monitor(d *data) map[string]any {
	c := pgConn("vdb")
	defer c.Close(ctx)
	const n = 100
	canaryRun := func(truth func(i int) []int32) point {
		return measure(n, truth, func(i int) []int32 {
			ids, err := pids(c, searchSQL, pgvector.NewVector(d.q(i)))
			must(err)
			return ids
		})
	}
	gt := func(i int) []int32 { return d.gt[i][:k] }
	base := canaryRun(gt)
	// два правила: абсолютный порог из гипотезы и падение от исходного
	// (ревизия после сессии A — абсолютный порог пропустил ef_search = 10)
	alarmAbs := func(p point) bool { return p.Recall < 0.9 || p.P50us > 5*base.P50us }
	alarm := func(p point) bool { return p.Recall < base.Recall-0.02 || p.P50us > 5*base.P50us }
	check := func(p point) map[string]any { return map[string]any{"point": p, "alarm": alarm(p), "alarm_abs": alarmAbs(p)} }
	res := map[string]any{"baseline": check(base)}

	pexec(c, "SET hnsw.ef_search = 10")
	p := canaryRun(gt)
	res["ef_search_10"] = check(p)
	pexec(c, "SET hnsw.ef_search = 40")

	pexec(c, "SET maintenance_work_mem = '2GB'")
	pexec(c, "DROP INDEX docs_hnsw")
	pexec(c, "CREATE INDEX docs_hnsw ON docs USING hnsw (emb vector_l2_ops) WITH (m = 16, ef_construction = 200)")
	p = canaryRun(gt)
	res["wrong_opclass"] = check(p)
	pexec(c, "DROP INDEX docs_hnsw")
	pexec(c, ipIndexSQL())

	r := rand.New(rand.NewSource(7))
	var del []int32
	for i, x := range r.Perm(len(d.corpus)) {
		if i < len(d.corpus)*3/10 {
			del = append(del, int32(x))
		}
	}
	sort.Slice(del, func(a, b int) bool { return del[a] < del[b] })
	pexec(c, "DELETE FROM docs WHERE id = ANY($1)", del)
	p = canaryRun(gt)
	res["stale_truth"] = check(p)
	res["stale_truth"].(map[string]any)["deleted"] = len(del)
	_, err := c.CopyFrom(ctx, pgx.Identifier{"docs"}, []string{"id", "emb"},
		pgx.CopyFromSlice(len(del), func(j int) ([]any, error) {
			return []any{del[j], pgvector.NewVector(d.corpus[del[j]])}, nil
		}))
	must(err)
	p = canaryRun(gt)
	res["restored"] = check(p)
	return map[string]any{"cmd": "monitor", "queries": n, "rules": "recall@10 ниже исходного больше чем на 0,02 или p50 > 5 × исходного",
		"rules_abs": "recall@10 < 0,9 или p50 > 5 × исходного", "checks": res}
}

// canary — recall контрольного набора, как его считает монитор.
func canary(d *data) map[string]any {
	c := pgConn("vdb")
	defer c.Close(ctx)
	var rec float64
	var ids [][]int32
	for i := 0; i < 100; i++ {
		got, err := pids(c, searchSQL, pgvector.NewVector(d.q(i)))
		must(err)
		ids = append(ids, got)
		rec += vec.Recall(got, d.gt[i], k)
	}
	return map[string]any{"cmd": "canary", "queries": 100, "recall_at_10": round(rec/100, 4), "ids": ids}
}

// model — модель B (MiniLM) против векторов модели A (e5) на первых 100 000
// документах; точный перебор без индекса.
func model(d *data) map[string]any {
	const nDocs = 100000
	bc, err := vec.ReadF32(filepath.Join(*outDir, "model-b", "corpus.f32"), 0)
	must(err)
	bq, err := vec.ReadF32(filepath.Join(*outDir, "model-b", "queries.f32"), 0)
	must(err)
	must(checkLen(len(bc), nDocs))
	a := d.corpus[:nDocs]
	r := rand.New(rand.NewSource(11))
	recoded := make([]bool, nDocs)
	for i, x := range r.Perm(nDocs) {
		if i < nDocs*3/10 {
			recoded[x] = true
		}
	}
	mix := make([][]float32, nDocs)
	for i := range mix {
		if recoded[i] {
			mix[i] = bc[i]
		} else {
			mix[i] = a[i]
		}
	}
	c := pgConn("vdb")
	defer c.Close(ctx)
	pexec(c, "DROP TABLE IF EXISTS docs_m")
	pexec(c, "CREATE TABLE docs_m (id int PRIMARY KEY, a vector(384), b vector(384), mix vector(384))")
	_, err = c.CopyFrom(ctx, pgx.Identifier{"docs_m"}, []string{"id", "a", "b", "mix"},
		pgx.CopyFromSlice(nDocs, func(i int) ([]any, error) {
			return []any{int32(i), pgvector.NewVector(a[i]), pgvector.NewVector(bc[i]), pgvector.NewVector(mix[i])}, nil
		}))
	must(err)
	truthA := make([][]int32, nq)
	for i := range truthA {
		truthA[i] = vec.Exact(d.q(i), a, k, vec.DotDist)
	}
	run := func(col string, query func(i int) []float32) (float64, float64) {
		var rec, recodedShare float64
		for i := 0; i < nq; i++ {
			ids, err := pids(c, fmt.Sprintf("SELECT id FROM docs_m ORDER BY %s <#> $1, id LIMIT 10", col), pgvector.NewVector(query(i)))
			must(err)
			rec += vec.Recall(ids, truthA[i], k)
			for _, id := range ids {
				if recoded[id] {
					recodedShare++
				}
			}
		}
		return round(rec/nq, 4), round(recodedShare/(nq*k), 4)
	}
	truthShare := 0.0
	for _, t := range truthA {
		for _, id := range t {
			if recoded[id] {
				truthShare++
			}
		}
	}
	truthShare = round(truthShare/(nq*k), 4)
	aOnA, _ := run("a", func(i int) []float32 { return d.q(i) })
	bOnA, _ := run("a", func(i int) []float32 { return bq[i] })
	mixRec, mixShare := run("mix", func(i int) []float32 { return d.q(i) })
	return map[string]any{"cmd": "model", "docs": nDocs, "queries": nq, "recoded": nDocs * 3 / 10,
		"a_on_a": aOnA, "b_on_a": bOnA, "mix_recall": mixRec, "recoded_share_in_results": mixShare,
		"recoded_share_in_truth": truthShare}
}

func checkLen(got, want int) error {
	if got != want {
		return fmt.Errorf("векторов модели B %d, ожидалось %d — сначала embed_b", got, want)
	}
	return nil
}
