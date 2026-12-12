package main

import (
	"time"

	"github.com/qdrant/go-client/qdrant"

	"vdb/operations/vec"
)

func qc() *qdrant.Client {
	c, err := qdrant.NewClient(&qdrant.Config{Host: "qdrant", Port: 6334})
	must(err)
	return c
}

func qready(c *qdrant.Client, coll string) {
	for {
		info, err := c.GetCollectionInfo(ctx, coll)
		must(err)
		pts, idx := info.GetPointsCount(), info.GetIndexedVectorsCount()
		if info.GetStatus() == qdrant.CollectionStatus_Green && (pts < 20000 || float64(idx) >= 0.97*float64(pts)) {
			return
		}
		time.Sleep(500 * time.Millisecond)
	}
}

// loadQdrant — коллекция name (docs_v1 / docs_v2) с HNSW M = m; alias — навесить алиас docs.
func loadQdrant(d *data, name string, m int, alias bool) map[string]any {
	c := qc()
	if name == "docs" {
		name = "docs_v1"
	}
	if ok, _ := c.CollectionExists(ctx, name); ok {
		must(c.DeleteCollection(ctx, name))
	}
	must(c.CreateCollection(ctx, &qdrant.CreateCollection{CollectionName: name,
		VectorsConfig: qdrant.NewVectorsConfig(&qdrant.VectorParams{Size: vec.Dim, Distance: qdrant.Distance_Dot}),
		HnswConfig:    &qdrant.HnswConfigDiff{M: qdrant.PtrOf(uint64(m)), EfConstruct: qdrant.PtrOf(uint64(200))}}))
	t := time.Now()
	for s := 0; s < len(d.corpus); s += 1000 {
		e := min(s+1000, len(d.corpus))
		pts := make([]*qdrant.PointStruct, 0, e-s)
		for i := s; i < e; i++ {
			pts = append(pts, &qdrant.PointStruct{Id: qdrant.NewIDNum(uint64(i)), Vectors: qdrant.NewVectorsDense(d.corpus[i])})
		}
		_, err := c.Upsert(ctx, &qdrant.UpsertPoints{CollectionName: name, Wait: qdrant.PtrOf(true), Points: pts})
		must(err)
	}
	qready(c, name)
	if alias {
		_ = c.DeleteAlias(ctx, "docs")
		must(c.CreateAlias(ctx, "docs", name))
	}
	return map[string]any{"cmd": "load", "engine": "qdrant", "collection": name, "m": m, "rows": len(d.corpus),
		"ready_s": round(time.Since(t).Seconds(), 1)}
}

func qsearch(c *qdrant.Client, coll string, q []float32) ([]int32, error) {
	res, err := c.Query(ctx, &qdrant.QueryPoints{CollectionName: coll, Query: qdrant.NewQueryDense(q), Limit: qdrant.PtrOf(uint64(k)),
		Params: &qdrant.SearchParams{HnswEf: qdrant.PtrOf(uint64(40))}})
	if err != nil {
		return nil, err
	}
	out := make([]int32, len(res))
	for i, r := range res {
		out[i] = int32(r.GetId().GetNum())
	}
	return out, nil
}

func searchQdrant(d *data, coll string) point {
	c := qc()
	return measure(nq, func(i int) []int32 { return d.gt[i][:k] }, func(i int) []int32 {
		ids, err := qsearch(c, coll, d.q(i))
		must(err)
		return ids
	})
}

// rebuildQdrant — новая коллекция docs_v2 (M = 32) рядом с docs_v1 под
// алиасом docs; поток запросов идёт через алиас, переключение — одной
// операцией UpdateAliases (удалить и создать). Поток запросов — на всю
// перестройку, а не только на переключение (правка по рецензии).
func rebuildQdrant(d *data) map[string]any {
	c := qc()
	base := searchQdrant(d, "docs")
	// поток запросов идёт всю перестройку — создание и загрузку docs_v2,
	// индексацию и переключение, — как у REINDEX CONCURRENTLY в PostgreSQL
	var ld map[string]any
	f := flow(func(i int) error {
		_, err := qsearch(c, "docs", d.q(i))
		return err
	}, func() {
		ld = loadQdrant(d, "docs_v2", 32, false)
		must(c.UpdateAliases(ctx, []*qdrant.AliasOperations{qdrant.NewAliasDelete("docs"), qdrant.NewAliasCreate("docs", "docs_v2")}))
	})
	after := searchQdrant(d, "docs")
	direct := searchQdrant(d, "docs_v2")
	return map[string]any{"cmd": "rebuild", "engine": "qdrant", "before": base, "load_v2": ld, "flow": f, "after": after,
		"v2_direct": direct}
}
