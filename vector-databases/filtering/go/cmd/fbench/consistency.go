package main

import (
	"fmt"

	"github.com/jackc/pgx/v5"
	"github.com/pgvector/pgvector-go"
	"github.com/qdrant/go-client/qdrant"

	"vdb/filtering/vec"
)

const (
	nRows  = 1000
	crashN = 10 // сбой — на каждом 10-м обновлении
)

// consistency — PostgreSQL как источник правды, Qdrant как поисковая копия.
// 1000 строк, у каждой вектор меняется на вектор другого документа. Сбой
// процесса записи моделируется на каждом 10-м обновлении.
//
//	dual    UPDATE в PostgreSQL, затем upsert в Qdrant; сбой — между ними
//	outbox  UPDATE и INSERT в outbox — одна транзакция; ретранслятор применяет
//	        записи outbox к Qdrant и удаляет их; сбой — после применения, до
//	        удаления; после «перезапуска» ретранслятор применяет запись ещё раз
func consistency(d *data) map[string]any {
	c := pgConn()
	defer c.Close(ctx)
	q := qc()
	reset := func() {
		pexec(c, "DROP TABLE IF EXISTS src, outbox")
		pexec(c, "CREATE TABLE src (id int PRIMARY KEY, emb vector(384) NOT NULL)")
		pexec(c, "CREATE TABLE outbox (seq bigserial PRIMARY KEY, id int NOT NULL, emb vector(384) NOT NULL)")
		_, err := c.CopyFrom(ctx, pgx.Identifier{"src"}, []string{"id", "emb"},
			pgx.CopyFromSlice(nRows, func(i int) ([]any, error) { return []any{int32(i), pgvector.NewVector(d.corpus[i])}, nil }))
		must(err)
		if ok, _ := q.CollectionExists(ctx, "src"); ok {
			must(q.DeleteCollection(ctx, "src"))
		}
		must(q.CreateCollection(ctx, &qdrant.CreateCollection{CollectionName: "src",
			VectorsConfig: qdrant.NewVectorsConfig(&qdrant.VectorParams{Size: vec.Dim, Distance: qdrant.Distance_Dot})}))
		for i := 0; i < nRows; i++ {
			upsertSrc(q, i, d.corpus[i])
		}
	}
	newVec := func(i int) []float32 { return d.corpus[nRows+i] }

	// контроль счётчика: до опыта копии равны, одно изменение только в
	// PostgreSQL — ровно одно расхождение
	reset()
	probe := [2]int{diverged(c, q)}
	pexec(c, "UPDATE src SET emb = $2 WHERE id = $1", 0, pgvector.NewVector(newVec(0)))
	probe[1] = diverged(c, q)

	reset()
	crashes := 0
	for i := 0; i < nRows; i++ {
		pexec(c, "UPDATE src SET emb = $2 WHERE id = $1", i, pgvector.NewVector(newVec(i)))
		if i%crashN == crashN-1 {
			crashes++ // процесс упал после COMMIT в PostgreSQL — до Qdrant запись не дошла
			continue
		}
		upsertSrc(q, i, newVec(i))
	}
	dual := map[string]any{"updates": nRows, "crashes": crashes, "diverged": diverged(c, q)}

	reset()
	for i := 0; i < nRows; i++ {
		tx, err := c.Begin(ctx)
		must(err)
		_, err = tx.Exec(ctx, "UPDATE src SET emb = $2 WHERE id = $1", i, pgvector.NewVector(newVec(i)))
		must(err)
		_, err = tx.Exec(ctx, "INSERT INTO outbox (id, emb) VALUES ($1, $2)", i, pgvector.NewVector(newVec(i)))
		must(err)
		must(tx.Commit(ctx))
	}
	applied, relayCrashes, restarts := 0, 0, 0
	crashed := map[int64]bool{}
	for {
		rows, err := c.Query(ctx, "SELECT seq, id, emb FROM outbox ORDER BY seq LIMIT 100")
		must(err)
		type rec struct {
			seq int64
			id  int
			emb pgvector.Vector
		}
		var batch []rec
		for rows.Next() {
			var r rec
			must(rows.Scan(&r.seq, &r.id, &r.emb))
			batch = append(batch, r)
		}
		must(rows.Err())
		if len(batch) == 0 {
			break
		}
		crash := false
		for _, r := range batch {
			upsertSrc(q, r.id, r.emb.Slice()) // идемпотентно: тот же id, тот же вектор
			applied++
			if r.seq%crashN == 0 && !crashed[r.seq] {
				crashed[r.seq] = true
				relayCrashes++
				crash = true // применили, но удалить запись не успели
				break
			}
			pexec(c, "DELETE FROM outbox WHERE seq = $1", r.seq)
		}
		if crash {
			restarts++ // ретранслятор перезапущен: читает outbox с начала
		}
	}
	outbox := map[string]any{"updates": nRows, "relay_crashes": relayCrashes, "restarts": restarts,
		"applied": applied, "reapplied": applied - nRows, "diverged": diverged(c, q)}
	return map[string]any{"cmd": "consistency", "probe": map[string]any{"equal": probe[0], "one_changed": probe[1]},
		"dual": dual, "outbox": outbox}
}

func upsertSrc(q *qdrant.Client, id int, v []float32) {
	_, err := q.Upsert(ctx, &qdrant.UpsertPoints{CollectionName: "src", Wait: qdrant.PtrOf(true),
		Points: []*qdrant.PointStruct{{Id: qdrant.NewIDNum(uint64(id)), Vectors: qdrant.NewVectorsDense(v)}}})
	must(err)
}

// diverged — у скольких строк вектор в Qdrant не совпадает с PostgreSQL.
func diverged(c *pgx.Conn, q *qdrant.Client) int {
	pgv := map[int][]float32{}
	rows, err := c.Query(ctx, "SELECT id, emb FROM src")
	must(err)
	for rows.Next() {
		var id int
		var v pgvector.Vector
		must(rows.Scan(&id, &v))
		pgv[id] = v.Slice()
	}
	must(rows.Err())
	ids := make([]*qdrant.PointId, 0, len(pgv))
	for id := range pgv {
		ids = append(ids, qdrant.NewIDNum(uint64(id)))
	}
	pts, err := q.Get(ctx, &qdrant.GetPoints{CollectionName: "src", Ids: ids, WithVectors: qdrant.NewWithVectors(true)})
	must(err)
	n := 0
	for _, p := range pts {
		// клиент 1.19 кладёт плотный вектор в Dense, поле Data пустое:
		// пустой вектор дал бы NaN в косинусе и ноль расхождений
		qv := p.GetVectors().GetVector().GetDense().GetData()
		if len(qv) != vec.Dim {
			panic(fmt.Sprintf("Qdrant вернул вектор длины %d для id %d", len(qv), p.GetId().GetNum()))
		}
		if vec.Cosine(qv, pgv[int(p.GetId().GetNum())]) < 0.9999 {
			n++
		}
	}
	return n + len(pgv) - len(pts)
}
