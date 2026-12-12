// obench — замеры стенда vector-databases/operations: перестройка индекса под
// потоком запросов, бэкап и восстановление, мониторинг recall, смена модели.
// Каждая подкоманда печатает одну строку JSON.
//
//	obench load    -engine pg|qdrant [-db vdb] [-collection docs_v1]
//	obench search  -engine pg|qdrant [-db vdb2] [-collection restored]   recall@10 и время при ef 40
//	obench rebuild -engine pg -mode concurrently|plain | -engine qdrant   операция под потоком запросов
//	obench monitor                                   контрольный набор и три регрессии (pgvector)
//	obench model                                     модель B по векторам A, смешанная колонка
//	obench snapshot                                  снапшот Qdrant и восстановление в коллекцию restored
//	obench canary                                    recall контрольного набора — для сверки с Java
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"sort"
	"sync"
	"time"

	"vdb/operations/vec"
)

const (
	k  = 10
	nq = 200
)

var (
	dataDir = flag.String("data", "/data/quora", "корпус из стенда dataset")
	outDir  = flag.String("out", "/out", "выход")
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
	rows            []int
	gt              [][]int32
}

func load(withCorpus bool) *data {
	d := &data{}
	var err error
	if withCorpus {
		d.corpus, err = vec.ReadF32(filepath.Join(*dataDir, "corpus.f32"), 0)
		must(err)
	}
	d.queries, err = vec.ReadF32(filepath.Join(*dataDir, "queries.f32"), 0)
	must(err)
	g, err := vec.ReadGT(*dataDir, 100)
	must(err)
	d.rows, d.gt = g.Rows[:nq], g.IDs[:nq]
	return d
}

func (d *data) q(i int) []float32 { return d.queries[d.rows[i]] }

type point struct {
	Recall float64 `json:"recall_at_10"`
	P50us  float64 `json:"p50_us"`
	P99us  float64 `json:"p99_us"`
}

func measure(n int, truth func(i int) []int32, run func(i int) []int32) point {
	for i := 0; i < n; i++ {
		run(i)
	}
	lat := make([]float64, n)
	var rec float64
	for i := 0; i < n; i++ {
		t := time.Now()
		got := run(i)
		lat[i] = float64(time.Since(t).Microseconds())
		rec += vec.Recall(got, truth(i), k)
	}
	sort.Float64s(lat)
	f := float64(n)
	return point{round(rec/f, 4), lat[int(0.5*f)], lat[min(n-1, int(0.99*f))]}
}

// flow — поток запросов одним клиентом, пока работает op: число запросов,
// ошибок, p50/p99/максимум задержки, и во время какой доли op шли ответы.
type flowStats struct {
	Queries int     `json:"queries"`
	Errors  int     `json:"errors"`
	P50us   float64 `json:"p50_us"`
	P99us   float64 `json:"p99_us"`
	MaxUs   float64 `json:"max_us"`
	OpS     float64 `json:"op_s"`
	FirstErr string `json:"first_error,omitempty"`
}

func flow(query func(i int) error, op func()) flowStats {
	var mu sync.Mutex
	var lat []float64
	errs := 0
	first := ""
	stop := make(chan struct{})
	done := make(chan struct{})
	go func() {
		defer close(done)
		for i := 0; ; i++ {
			select {
			case <-stop:
				return
			default:
			}
			t := time.Now()
			err := query(i % nq)
			el := float64(time.Since(t).Microseconds())
			mu.Lock()
			lat = append(lat, el)
			if err != nil {
				errs++
				if first == "" {
					first = err.Error()
				}
			}
			mu.Unlock()
		}
	}()
	time.Sleep(2 * time.Second) // поток идёт и до начала операции
	t := time.Now()
	op()
	opS := time.Since(t).Seconds()
	time.Sleep(2 * time.Second)
	close(stop)
	<-done
	sort.Float64s(lat)
	n := len(lat)
	return flowStats{n, errs, lat[n/2], lat[min(n-1, n*99/100)], lat[n-1], round(opS, 1), first}
}

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "obench load|search|rebuild|monitor|model|canary [флаги]")
		os.Exit(2)
	}
	cmd := os.Args[1]
	fs := flag.CommandLine
	engine := fs.String("engine", "pg", "pg | qdrant")
	db := fs.String("db", "vdb", "база PostgreSQL")
	collection := fs.String("collection", "docs", "коллекция или алиас Qdrant")
	mode := fs.String("mode", "concurrently", "rebuild pg: concurrently | plain")
	must(fs.Parse(os.Args[2:]))
	switch cmd {
	case "load":
		d := load(true)
		if *engine == "pg" {
			emit(loadPG(d, *db))
		} else {
			emit(loadQdrant(d, *collection, 16, true))
		}
	case "search":
		d := load(false)
		var p point
		if *engine == "pg" {
			p = searchPG(d, *db)
		} else {
			p = searchQdrant(d, *collection)
		}
		emit(map[string]any{"cmd": "search", "engine": *engine, "db": *db, "collection": *collection, "point": p})
	case "rebuild":
		if *engine == "pg" {
			emit(rebuildPG(load(false), *mode))
		} else {
			emit(rebuildQdrant(load(true)))
		}
	case "monitor":
		emit(monitor(load(true)))
	case "model":
		emit(model(load(true)))
	case "snapshot":
		emit(snapshotQdrant())
	case "canary":
		emit(canary(load(false)))
	default:
		fmt.Fprintln(os.Stderr, "неизвестная команда", cmd)
		os.Exit(2)
	}
}
