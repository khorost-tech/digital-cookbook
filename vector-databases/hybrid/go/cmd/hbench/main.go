// hbench — замеры стенда vector-databases/hybrid: лексический поиск, вектор и
// гибриды на BEIR FiQA и Quora, качество по разметке BEIR. Каждая подкоманда
// печатает одну строку JSON; прогоны (top-100 на запрос) пишутся в /out/runs.
//
//	hbench load    -corpus fiqa                       таблица в PostgreSQL и класс в Weaviate
//	hbench run     -corpus fiqa -method pg-rrf         прогон метода → /out/runs/fiqa-pg-rrf.tsv
//	hbench metrics -corpus fiqa -runs a,b,…           nDCG@10 и recall@100 по разметке
//	hbench terms   -corpus fiqa -lex pg-fts -vec pg-vector   выигрыши лексики над вектором: точные термины и остальные
//	hbench scale   -corpus fiqa                        RRF и взвешенная сумма при умножении векторного скора на 1000
//	hbench fuse    -corpus fiqa [-lex wv-bm25 -vec pg-vector -name rrf-bm25]   RRF в Go по двум прогонам
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/pgvector/pgvector-go"
	pgxvec "github.com/pgvector/pgvector-go/pgx"
)

const depth = 100

var (
	dataDir = flag.String("data", "/data", "каталог data стенда dataset")
	dsn     = flag.String("dsn", "postgres://postgres:pg@pg:5432/vdb", "PostgreSQL")
	outDir  = flag.String("out", "/out/runs", "каталог прогонов")
	ctx     = context.Background()
)

func must(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func emit(v any) {
	b, err := json.Marshal(v)
	must(err)
	fmt.Println(string(b))
}

func round(x float64, d int) float64 {
	p := math.Pow(10, float64(d))
	return math.Round(x*p) / p
}

func pg() *pgx.Conn {
	c, err := pgx.Connect(ctx, *dsn)
	must(err)
	_, err = c.Exec(ctx, "CREATE EXTENSION IF NOT EXISTS vector")
	must(err)
	must(pgxvec.RegisterTypes(ctx, c))
	return c
}

func table(corpus string) string { return "docs_" + corpus }

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "hbench load|run|metrics|terms|scale|fuse|bootstrap [флаги]")
		os.Exit(2)
	}
	cmd := os.Args[1]
	fs := flag.CommandLine
	corpus := fs.String("corpus", "fiqa", "fiqa | quora")
	method := fs.String("method", "pg-rrf", "метод для run")
	runs := fs.String("runs", "", "прогоны для metrics через запятую")
	lex := fs.String("lex", "pg-fts", "лексический прогон для terms")
	vecRun := fs.String("vec", "pg-vector", "векторный прогон для terms")
	limit := fs.Int("q", 1000, "запросов (quora — из истины стенда dataset)")
	name := fs.String("name", "go-rrf", "имя прогона для fuse")
	runA := fs.String("a", "rrf-bm25", "прогон A для bootstrap")
	runB := fs.String("b", "pg-vector", "прогон B для bootstrap")
	resamples := fs.Int("n", 10000, "повторов bootstrap")
	must(fs.Parse(os.Args[2:]))
	must(os.MkdirAll(*outDir, 0o755))

	switch cmd {
	case "load":
		c := loadCorpus(*corpus, true, *limit)
		emit(map[string]any{"cmd": "load", "corpus": *corpus, "pg": loadPG(c), "weaviate": loadWeaviate(c)})
	case "run":
		c := loadCorpus(*corpus, false, *limit)
		t := time.Now()
		lists := runMethod(c, *method)
		el := time.Since(t)
		writeRun(c, *corpus+"-"+*method, lists)
		emit(map[string]any{"cmd": "run", "corpus": *corpus, "method": *method, "queries": len(c.qids),
			"ms_per_query": round(float64(el.Milliseconds())/float64(len(c.qids)), 2)})
	case "metrics":
		c := loadCorpus(*corpus, false, *limit)
		out := map[string]any{}
		for _, name := range strings.Split(*runs, ",") {
			n, r := evaluate(c, readRun(*corpus+"-"+name))
			out[name] = map[string]any{"queries": n, "ndcg_at_10": round(r[0], 6), "recall_at_100": round(r[1], 6)}
		}
		emit(map[string]any{"cmd": "metrics", "corpus": *corpus, "runs": out})
	case "terms":
		terms(loadCorpus(*corpus, false, *limit), *lex, *vecRun)
	case "scale":
		scale(loadCorpus(*corpus, false, *limit))
	case "bootstrap":
		emit(bootstrap(loadCorpus(*corpus, false, *limit), *runA, *runB, *resamples))
	case "fuse":
		c := loadCorpus(*corpus, false, *limit)
		f, v := readRun(*corpus+"-"+*lex), readRun(*corpus+"-"+*vecRun)
		lists := map[string][]string{}
		for _, q := range c.qids {
			lists[q] = rrfIDs(f[q], v[q])
		}
		writeRun(c, *corpus+"-"+*name, lists)
		emit(map[string]any{"cmd": "fuse", "corpus": *corpus, "lex": *lex, "vec": *vecRun, "name": *name, "queries": len(c.qids)})
	default:
		fmt.Fprintln(os.Stderr, "неизвестная команда", cmd)
		os.Exit(2)
	}
}

// rrfIDs — RRF двух списков id BEIR, k = 60; при равенстве скоров —
// лексикографически меньший id, как в SQL-версии и в Java.
func rrfIDs(a, b []string) []string {
	score := map[string]float64{}
	for _, l := range [][]string{a, b} {
		for i, d := range l {
			score[d] += 1 / float64(60+i+1)
		}
	}
	out := make([]string, 0, len(score))
	for d := range score {
		out = append(out, d)
	}
	sort.Slice(out, func(x, y int) bool {
		if score[out[x]] != score[out[y]] {
			return score[out[x]] > score[out[y]]
		}
		return out[x] < out[y]
	})
	if len(out) > depth {
		out = out[:depth]
	}
	return out
}

// topK — k лучших по скору, при равенстве — меньший номер строки.
func topK(s map[int]float64, k int) []int {
	out := make([]int, 0, len(s))
	for id := range s {
		out = append(out, id)
	}
	sort.Slice(out, func(a, b int) bool {
		if s[out[a]] != s[out[b]] {
			return s[out[a]] > s[out[b]]
		}
		return out[a] < out[b]
	})
	if len(out) > k {
		out = out[:k]
	}
	return out
}

func writeRun(c *corpusData, name string, lists map[string][]string) {
	f, err := os.Create(filepath.Join(*outDir, name+".tsv"))
	must(err)
	defer f.Close()
	for _, q := range c.qids {
		for i, d := range lists[q] {
			fmt.Fprintf(f, "%s\t%s\t%d\n", q, d, i+1)
		}
	}
}

func readRun(name string) map[string][]string {
	out := map[string][]string{}
	for _, line := range readLines(filepath.Join(*outDir, name+".tsv")) {
		if line == "" {
			continue
		}
		p := strings.Split(line, "\t")
		out[p[0]] = append(out[p[0]], p[1])
	}
	return out
}

// evaluate — средние nDCG@10 и recall@100 по запросам с разметкой.
func evaluate(c *corpusData, run map[string][]string) (int, [2]float64) {
	var s [2]float64
	n := 0
	for _, q := range c.qids {
		rel, ok := c.qrels[q]
		if !ok {
			continue
		}
		n++
		s[0] += ndcg(run[q], rel, 10)
		s[1] += recallAt(run[q], rel, depth)
	}
	return n, [2]float64{s[0] / float64(n), s[1] / float64(n)}
}

var exactTerms = regexp.MustCompile(`[0-9]|\b[A-Z]{2,}\b`)

// terms — на скольких запросах лексика по nDCG@10 выше вектора: с точными
// терминами (правило в expected.json) и без.
func terms(c *corpusData, lexName, vecName string) {
	lx, vc := readRun(c.name+"-"+lexName), readRun(c.name+"-"+vecName)
	type cnt struct{ n, lexWins, vecWins int }
	var withT, without cnt
	for i, q := range c.qids {
		rel, ok := c.qrels[q]
		if !ok {
			continue
		}
		a, b := ndcg(lx[q], rel, 10), ndcg(vc[q], rel, 10)
		p := &without
		if exactTerms.MatchString(c.qtexts[i]) {
			p = &withT
		}
		p.n++
		if a > b {
			p.lexWins++
		} else if b > a {
			p.vecWins++
		}
	}
	share := func(x cnt) map[string]any {
		return map[string]any{"queries": x.n, "lex_wins": x.lexWins, "vec_wins": x.vecWins,
			"lex_win_share": round(float64(x.lexWins)/float64(x.n), 4)}
	}
	emit(map[string]any{"cmd": "terms", "corpus": c.name, "lex": lexName, "vec": vecName,
		"exact_terms": share(withT), "others": share(without)})
}

// scale — взвешенная сумма скоров без нормировки против RRF при умножении
// векторного скора на 1000: у скольких запросов меняется top-10.
func scale(c *corpusData) {
	conn := pg()
	defer conn.Close(ctx)
	changedSum, changedRRF := 0, 0
	for i := range c.qids {
		f := scored(conn, ftsSQL(c.name, true), c.qtexts[i])
		v := scored(conn, vecSQL(c.name, true), pgvector.NewVector(c.qvecs[i]))
		top := func(mult float64) []int {
			s := map[int]float64{}
			for id, x := range f {
				s[id] += x
			}
			for id, x := range v {
				s[id] += mult * x
			}
			return topK(s, 10)
		}
		if !equal(top(1), top(1000)) {
			changedSum++
		}
		rank := func(m map[int]float64, mult float64) []int {
			s := map[int]float64{}
			for id, x := range m {
				s[id] = mult * x
			}
			return topK(s, depth)
		}
		r1 := rrf([][]int{rank(f, 1), rank(v, 1)}, 60, 10)
		r2 := rrf([][]int{rank(f, 1), rank(v, 1000)}, 60, 10)
		if !equal(r1, r2) {
			changedRRF++
		}
	}
	emit(map[string]any{"cmd": "scale", "corpus": c.name, "queries": len(c.qids),
		"weighted_raw_changed": changedSum, "rrf_changed": changedRRF})
}

func equal(a, b []int) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

func scored(c *pgx.Conn, sql string, arg any) map[int]float64 {
	rows, err := c.Query(ctx, sql, arg)
	must(err)
	out := map[int]float64{}
	for rows.Next() {
		var id int
		var s float64
		must(rows.Scan(&id, &s))
		out[id] = s
	}
	must(rows.Err())
	return out
}

func atoi(s string) int {
	n, err := strconv.Atoi(s)
	must(err)
	return n
}
