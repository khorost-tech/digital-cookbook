// fbench — замеры стенда vector-databases/filtering: фильтр, связанный со
// смыслом запроса (темы k-means), арендаторы, удаления и согласованность
// PostgreSQL ↔ Qdrant. Каждая подкоманда печатает одну строку JSON.
//
//	fbench topics                                 темы документов и запросов → /out/topics.json
//	fbench load    -engine pg|qdrant [-tenants]   таблица / коллекция с темой, индекс HNSW
//	fbench search  -engine pg|qdrant -mode same|other   фильтр topic = своя / чужая тема
//	fbench churn   -engine pg|qdrant              удалить 30%, вакуум/оптимизация, перестройка, вернуть
//	fbench consistency                            двойная запись и outbox со сбоями
//	fbench dump    -mode same                     выдача Qdrant по своей теме — для сверки с Java
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"math"
	"math/rand"
	"os"
	"path/filepath"
	"sort"
	"time"

	"vdb/filtering/kmeans"
	"vdb/filtering/vec"
)

const (
	k       = 10
	nTopics = 10
	nq      = 200
)

var (
	dataDir = flag.String("data", "/data/quora", "корпус из стенда dataset")
	outDir  = flag.String("out", "/out", "каталог тем и прогонов")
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

type data struct {
	corpus, queries [][]float32
	rows            []int // запросы — строки queries.f32 из истины
	gtIDs           [][]int32
	docTopic        []int
	qTopic          []int
}

func load(withTopics bool) *data {
	d := &data{}
	var err error
	d.corpus, err = vec.ReadF32(filepath.Join(*dataDir, "corpus.f32"), 0)
	must(err)
	d.queries, err = vec.ReadF32(filepath.Join(*dataDir, "queries.f32"), 0)
	must(err)
	gt, err := vec.ReadGT(*dataDir, 100)
	must(err)
	d.rows, d.gtIDs = gt.Rows[:nq], gt.IDs[:nq]
	if withTopics {
		b, err := os.ReadFile(filepath.Join(*outDir, "topics.json"))
		must(err)
		var t struct {
			Doc   []int `json:"doc"`
			Query []int `json:"query"`
		}
		must(json.Unmarshal(b, &t))
		d.docTopic, d.qTopic = t.Doc, t.Query
	}
	return d
}

// topics — k-means на каждом 10-м векторе (20 итераций, seed 1), тема каждого
// документа и каждого из nq запросов — ближайший центроид.
func topics() {
	d := load(false)
	var train [][]float32
	for i := 0; i < len(d.corpus); i += 10 {
		train = append(train, d.corpus[i])
	}
	cent := kmeans.KMeans(train, nTopics, 20, 1)
	doc := make([]int, len(d.corpus))
	kmeans.Assign(d.corpus, cent, doc)
	q := make([]int, nq)
	for i, r := range d.rows {
		q[i] = kmeans.Nearest(d.queries[r], cent)
	}
	b, err := json.Marshal(map[string]any{"doc": doc, "query": q})
	must(err)
	must(os.WriteFile(filepath.Join(*outDir, "topics.json"), b, 0o644))
	sizes := make([]int, nTopics)
	for _, t := range doc {
		sizes[t]++
	}
	emit(map[string]any{"cmd": "topics", "sizes": sizes, "docs": len(doc)})
}

// target — тема фильтра для запроса i: своя или «противоположная».
func target(d *data, i int, mode string) int {
	if mode == "other" {
		return (d.qTopic[i] + nTopics/2) % nTopics
	}
	return d.qTopic[i]
}

// truthFor — точный перебор по документам с темой t (и не удалённым).
func truthFor(d *data, q []float32, t int, alive func(int) bool) []int32 {
	type h struct {
		i int32
		s float32
	}
	var best []h
	for i, v := range d.corpus {
		if d.docTopic[i] != t || (alive != nil && !alive(i)) {
			continue
		}
		s := vec.Dot(q, v)
		if len(best) == k && s <= best[k-1].s {
			continue
		}
		j := len(best)
		for j > 0 && best[j-1].s < s {
			j--
		}
		best = append(best, h{})
		copy(best[j+1:], best[j:])
		best[j] = h{int32(i), s}
		if len(best) > k {
			best = best[:k]
		}
	}
	out := make([]int32, len(best))
	for i, x := range best {
		out[i] = x.i
	}
	return out
}

// truthAlive — точный перебор без фильтра по тем, кто не удалён.
func truthAlive(d *data, q []float32, alive func(int) bool) []int32 {
	type h struct {
		i int32
		s float32
	}
	var best []h
	for i, v := range d.corpus {
		if !alive(i) {
			continue
		}
		s := vec.Dot(q, v)
		if len(best) == k && s <= best[k-1].s {
			continue
		}
		j := len(best)
		for j > 0 && best[j-1].s < s {
			j--
		}
		best = append(best, h{})
		copy(best[j+1:], best[j:])
		best[j] = h{int32(i), s}
		if len(best) > k {
			best = best[:k]
		}
	}
	out := make([]int32, len(best))
	for i, x := range best {
		out[i] = x.i
	}
	return out
}

type point struct {
	Recall float64 `json:"recall_at_10"`
	Rows   float64 `json:"rows_per_query"`
	P50us  float64 `json:"p50_us"`
	P99us  float64 `json:"p99_us"`
}

// measure — серия запросов с прогревом, по одному.
func measure(truth [][]int32, run func(i int) []int32) point {
	for i := range truth {
		run(i)
	}
	lat := make([]float64, len(truth))
	var rec, rows float64
	for i := range truth {
		t := time.Now()
		got := run(i)
		lat[i] = float64(time.Since(t).Microseconds())
		rows += float64(len(got))
		rec += vec.Recall(got, truth[i], k)
	}
	sort.Float64s(lat)
	n := float64(len(truth))
	return point{round(rec/n, 4), round(rows/n, 2), lat[int(0.5*n)], lat[min(len(lat)-1, int(0.99*n))]}
}

// deleted — детерминированные 30% корпуса.
func deletedSet(n int) []int {
	r := rand.New(rand.NewSource(7))
	var out []int
	for i, p := range r.Perm(n) {
		if i < n*3/10 {
			out = append(out, p)
		}
	}
	sort.Ints(out)
	return out
}

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "fbench topics|load|search|churn|consistency|ordering|dump [флаги]")
		os.Exit(2)
	}
	cmd := os.Args[1]
	fs := flag.CommandLine
	engine := fs.String("engine", "pg", "pg | qdrant")
	mode := fs.String("mode", "same", "same | other")
	tenants := fs.Bool("tenants", false, "графы по арендатору (Qdrant) / частичные индексы (pgvector)")
	must(fs.Parse(os.Args[2:]))
	switch cmd {
	case "topics":
		topics()
	case "load":
		d := load(true)
		if *engine == "pg" {
			emit(loadPG(d, *tenants))
		} else {
			emit(loadQdrant(d, *tenants))
		}
	case "search":
		d := load(true)
		truth := make([][]int32, nq)
		for i, r := range d.rows {
			truth[i] = truthFor(d, d.queries[r], target(d, i, *mode), nil)
		}
		var p point
		var plan string
		if *engine == "pg" {
			p, plan = searchPG(d, *mode, *tenants, truth)
		} else {
			p = searchQdrant(d, *mode, truth)
		}
		emit(map[string]any{"cmd": "search", "engine": *engine, "mode": *mode, "tenants": *tenants, "plan": plan, "point": p})
	case "churn":
		d := load(true)
		if *engine == "pg" {
			emit(churnPG(d))
		} else {
			emit(churnQdrant(d))
		}
	case "consistency":
		emit(consistency(load(false)))
	case "ordering":
		emit(ordering(load(false)))
	case "dump":
		d := load(true)
		emit(map[string]any{"cmd": "dump", "mode": *mode, "ids": dumpQdrant(d, *mode)})
	default:
		fmt.Fprintln(os.Stderr, "неизвестная команда", cmd)
		os.Exit(2)
	}
}
