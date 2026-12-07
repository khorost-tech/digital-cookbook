package main

import (
	"fmt"
	"time"

	"github.com/qdrant/go-client/qdrant"

	"vdb/filtering/vec"
)

func qc() *qdrant.Client {
	c, err := qdrant.NewClient(&qdrant.Config{Host: "qdrant", Port: 6334})
	must(err)
	return c
}

func topicKey(t int) string { return fmt.Sprintf("t%d", t) }

// qready — коллекция «зелёная» и проиндексировано не меньше 97% точек.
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

func qupsert(c *qdrant.Client, coll string, d *data, ids []int, vecs func(int) []float32) {
	for s := 0; s < len(ids); s += 1000 {
		e := min(s+1000, len(ids))
		pts := make([]*qdrant.PointStruct, 0, e-s)
		for _, i := range ids[s:e] {
			payload := map[string]any{}
			if d.docTopic != nil {
				payload["topic"] = topicKey(d.docTopic[i])
			}
			pts = append(pts, &qdrant.PointStruct{Id: qdrant.NewIDNum(uint64(i)), Vectors: qdrant.NewVectorsDense(vecs(i)),
				Payload: qdrant.NewValueMap(payload)})
		}
		_, err := c.Upsert(ctx, &qdrant.UpsertPoints{CollectionName: "docs", Wait: qdrant.PtrOf(true), Points: pts})
		must(err)
	}
}

// loadQdrant — без -tenants: общий граф и индекс keyword по теме; с -tenants:
// m = 0 (общего графа нет), payload_m = 16 — графы внутри каждого значения
// поля с is_tenant.
func loadQdrant(d *data, tenants bool) map[string]any {
	c := qc()
	if ok, _ := c.CollectionExists(ctx, "docs"); ok {
		must(c.DeleteCollection(ctx, "docs"))
	}
	hnsw := &qdrant.HnswConfigDiff{M: qdrant.PtrOf(uint64(16)), EfConstruct: qdrant.PtrOf(uint64(200))}
	if tenants {
		hnsw.M, hnsw.PayloadM = qdrant.PtrOf(uint64(0)), qdrant.PtrOf(uint64(16))
	}
	must(c.CreateCollection(ctx, &qdrant.CreateCollection{CollectionName: "docs",
		VectorsConfig: qdrant.NewVectorsConfig(&qdrant.VectorParams{Size: vec.Dim, Distance: qdrant.Distance_Dot}), HnswConfig: hnsw}))
	_, err := c.CreateFieldIndex(ctx, &qdrant.CreateFieldIndexCollection{CollectionName: "docs", FieldName: "topic",
		FieldType: qdrant.FieldType_FieldTypeKeyword.Enum(), Wait: qdrant.PtrOf(true),
		FieldIndexParams: qdrant.NewPayloadIndexParamsKeyword(&qdrant.KeywordIndexParams{IsTenant: qdrant.PtrOf(tenants)})})
	must(err)
	ids := make([]int, len(d.corpus))
	for i := range ids {
		ids[i] = i
	}
	t := time.Now()
	qupsert(c, "docs", d, ids, func(i int) []float32 { return d.corpus[i] })
	qready(c, "docs")
	return map[string]any{"cmd": "load", "engine": "qdrant", "tenants": tenants, "rows": len(ids),
		"ready_s": round(time.Since(t).Seconds(), 1)}
}

func qsearch(c *qdrant.Client, q []float32, f *qdrant.Filter) []int32 {
	res, err := c.Query(ctx, &qdrant.QueryPoints{CollectionName: "docs", Query: qdrant.NewQueryDense(q), Limit: qdrant.PtrOf(uint64(k)),
		Params: &qdrant.SearchParams{HnswEf: qdrant.PtrOf(uint64(40))}, Filter: f})
	must(err)
	out := make([]int32, len(res))
	for i, r := range res {
		out[i] = int32(r.GetId().GetNum())
	}
	return out
}

func topicFilter(t int) *qdrant.Filter {
	return &qdrant.Filter{Must: []*qdrant.Condition{qdrant.NewMatchKeyword("topic", topicKey(t))}}
}

func searchQdrant(d *data, mode string, truth [][]int32) point {
	c := qc()
	return measure(truth, func(i int) []int32 {
		return qsearch(c, d.queries[d.rows[i]], topicFilter(target(d, i, mode)))
	})
}

func dumpQdrant(d *data, mode string) [][]int32 {
	c := qc()
	var out [][]int32
	for i, r := range d.rows {
		out = append(out, qsearch(c, d.queries[r], topicFilter(target(d, i, mode))))
	}
	return out
}

// churnQdrant — удалить 30%, сразу искать, дождаться оптимизатора, вернуть удалённые.
func churnQdrant(d *data) map[string]any {
	c := qc()
	del := deletedSet(len(d.corpus))
	dead := make([]bool, len(d.corpus))
	for _, i := range del {
		dead[i] = true
	}
	alive := func(i int) bool { return !dead[i] }
	full := make([][]int32, nq)
	rest := make([][]int32, nq)
	for i, r := range d.rows {
		full[i] = d.gtIDs[i][:k]
		rest[i] = truthAlive(d, d.queries[r], alive)
	}
	search := func(t [][]int32) point {
		return measure(t, func(i int) []int32 { return qsearch(c, d.queries[d.rows[i]], nil) })
	}
	info := func() map[string]any {
		x, err := c.GetCollectionInfo(ctx, "docs")
		must(err)
		return map[string]any{"points": x.GetPointsCount(), "indexed": x.GetIndexedVectorsCount(), "segments": x.GetSegmentsCount(),
			"status": x.GetStatus().String()}
	}
	steps := map[string]any{"before": map[string]any{"point": search(full), "info": info()}}
	t := time.Now()
	for s := 0; s < len(del); s += 5000 {
		e := min(s+5000, len(del))
		ids := make([]*qdrant.PointId, 0, e-s)
		for _, i := range del[s:e] {
			ids = append(ids, qdrant.NewIDNum(uint64(i)))
		}
		_, err := c.Delete(ctx, &qdrant.DeletePoints{CollectionName: "docs", Wait: qdrant.PtrOf(true), Points: qdrant.NewPointsSelectorIDs(ids)})
		must(err)
	}
	steps["deleted"] = map[string]any{"rows": len(del), "s": round(time.Since(t).Seconds(), 1)}
	steps["after_delete"] = map[string]any{"point": search(rest), "info": info()}
	t = time.Now()
	qready(c, "docs")
	steps["after_optimize"] = map[string]any{"point": search(rest), "info": info(), "wait_s": round(time.Since(t).Seconds(), 1)}
	qupsert(c, "docs", d, del, func(i int) []float32 { return d.corpus[i] })
	qready(c, "docs")
	steps["after_reinsert"] = map[string]any{"point": search(full), "info": info()}
	return map[string]any{"cmd": "churn", "engine": "qdrant", "steps": steps}
}
