package main

import (
	"math/rand"

	"github.com/jackc/pgx/v5"
	"github.com/pgvector/pgvector-go"
	"github.com/qdrant/go-client/qdrant"

	"vdb/filtering/vec"
)

// ordering — несколько версий одного документа в outbox и доставка не по
// порядку. 200 документов, у каждого три события: v1 — вставка, v2 —
// обновление, v3 — обновление или (у каждого пятого) удаление. Три способа
// доставки к Qdrant:
//
//	unordered   события в перемешанном порядке (параллельные ретрансляторы
//	            без разбиения по документу) плюс повтор каждого десятого v2 в
//	            конце (перезапуск); upsert и delete как есть
//	ordered     события по порядку outbox; перезапуск каждые 50 событий
//	            откатывает чтение на 10 назад и применяет их ещё раз
//	guarded     тот же беспорядок, что unordered, но ретранслятор помнит
//	            применённую версию документа (и удаление — как надгробие) и
//	            пропускает события не новее неё
const (
	ordDocs   = 200
	ordDelete = 5  // удаление — у каждого пятого документа на v3
	ordReplay = 10 // повтор — каждый десятый v2
)

type ordEvent struct {
	seq, id, ver int
	del          bool
	emb          []float32
}

func ordering(d *data) map[string]any {
	c := pgConn()
	defer c.Close(ctx)
	q := qc()

	var events []ordEvent
	for id := 0; id < ordDocs; id++ {
		for ver := 1; ver <= 3; ver++ {
			e := ordEvent{id: id, ver: ver, emb: d.corpus[(ver-1)*1000+id]}
			if ver == 3 && id%ordDelete == 0 {
				e.del, e.emb = true, nil
			}
			events = append(events, e)
		}
	}
	// порядок outbox: версии одного документа идут друг за другом, документы
	// перемежаются (как приходят изменения от разных клиентов)
	r := rand.New(rand.NewSource(13))
	r.Shuffle(len(events), func(a, b int) { events[a], events[b] = events[b], events[a] })
	stable := make([]ordEvent, 0, len(events))
	next := map[int]int{}
	for len(stable) < len(events) {
		for _, e := range events {
			if e.ver == next[e.id]+1 {
				stable = append(stable, e)
				next[e.id] = e.ver
			}
		}
	}
	for i := range stable {
		stable[i].seq = i + 1
	}

	// источник правды — итог в PostgreSQL
	pexec(c, "DROP TABLE IF EXISTS ord_src")
	pexec(c, "CREATE TABLE ord_src (id int PRIMARY KEY, ver int NOT NULL, emb vector(384))")
	for _, e := range stable {
		if e.del {
			pexec(c, "DELETE FROM ord_src WHERE id = $1", e.id)
		} else {
			pexec(c, "INSERT INTO ord_src (id, ver, emb) VALUES ($1, $2, $3) ON CONFLICT (id) DO UPDATE SET ver = $2, emb = $3",
				e.id, e.ver, pgvector.NewVector(e.emb))
		}
	}

	shuffled := append([]ordEvent(nil), stable...)
	r.Shuffle(len(shuffled), func(a, b int) { shuffled[a], shuffled[b] = shuffled[b], shuffled[a] })
	for _, e := range stable {
		if e.ver == 2 && e.id%ordReplay == 0 {
			shuffled = append(shuffled, e) // перезапуск: старое событие ещё раз, после новых
		}
	}
	var ordered []ordEvent
	for i := 0; i < len(stable); i++ {
		ordered = append(ordered, stable[i])
		if (i+1)%50 == 0 {
			ordered = append(ordered, stable[i-9:i+1]...) // откат на 10 и повтор
		}
	}

	res := map[string]any{"cmd": "ordering", "docs": ordDocs, "events": len(stable)}
	// guarded-restart и durable — по второй рецензии: перезапуск посреди потока.
	// В guarded-restart состояние версий в памяти и теряется; в durable оно в
	// таблице PostgreSQL, а каждое 25-е событие ещё и «падает» между записью в
	// Qdrant и фиксацией версии — после перезапуска оно приходит снова.
	for _, v := range []struct {
		name           string
		seq            []ordEvent
		guard, durable bool
		restartAt      int
		crashEvery     int
	}{{"unordered", shuffled, false, false, 0, 0}, {"ordered", ordered, false, false, 0, 0},
		{"guarded", shuffled, true, false, 0, 0},
		{"guarded-restart", shuffled, true, false, len(shuffled) / 2, 0},
		{"durable", shuffled, true, true, len(shuffled) / 2, 25}} {
		coll := "ord_" + v.name
		if ok, _ := q.CollectionExists(ctx, coll); ok {
			must(q.DeleteCollection(ctx, coll))
		}
		must(q.CreateCollection(ctx, &qdrant.CreateCollection{CollectionName: coll,
			VectorsConfig: qdrant.NewVectorsConfig(&qdrant.VectorParams{Size: vec.Dim, Distance: qdrant.Distance_Dot})}))
		pexec(c, "DROP TABLE IF EXISTS ord_applied")
		pexec(c, "CREATE TABLE ord_applied (id int PRIMARY KEY, ver int NOT NULL)")
		applied := map[int]int{} // состояние ретранслятора: версия, включая надгробия удалений
		reload := func() {
			applied = map[int]int{}
			if !v.durable {
				return // в памяти: после перезапуска пусто
			}
			rows, err := c.Query(ctx, "SELECT id, ver FROM ord_applied")
			must(err)
			for rows.Next() {
				var id, ver int
				must(rows.Scan(&id, &ver))
				applied[id] = ver
			}
			must(rows.Err())
		}
		skipped, restarts, crashes := 0, 0, 0
		queue := append([]ordEvent(nil), v.seq...)
		for n := 0; n < len(queue); n++ {
			e := queue[n]
			if v.restartAt > 0 && n == v.restartAt {
				reload()
				restarts++
			}
			if v.guard && e.ver <= applied[e.id] {
				skipped++
				continue
			}
			if e.del {
				_, err := q.Delete(ctx, &qdrant.DeletePoints{CollectionName: coll, Wait: qdrant.PtrOf(true),
					Points: qdrant.NewPointsSelectorIDs([]*qdrant.PointId{qdrant.NewIDNum(uint64(e.id))})})
				must(err)
			} else {
				_, err := q.Upsert(ctx, &qdrant.UpsertPoints{CollectionName: coll, Wait: qdrant.PtrOf(true),
					Points: []*qdrant.PointStruct{{Id: qdrant.NewIDNum(uint64(e.id)), Vectors: qdrant.NewVectorsDense(e.emb)}}})
				must(err)
			}
			if v.crashEvery > 0 && (n+1)%v.crashEvery == 0 && n < len(v.seq) {
				// записано в Qdrant, версия не зафиксирована: перезапуск, событие придёт снова
				crashes++
				reload()
				queue = append(queue[:n+1], append([]ordEvent{e}, queue[n+1:]...)...)
				continue
			}
			applied[e.id] = e.ver
			if v.durable {
				pexec(c, "INSERT INTO ord_applied (id, ver) VALUES ($1, $2) ON CONFLICT (id) DO UPDATE SET ver = $2", e.id, e.ver)
			}
		}
		stale, resurrected, missing := ordCompare(c, q, coll)
		res[v.name] = map[string]any{"delivered": len(queue), "skipped": skipped, "stale": stale,
			"resurrected": resurrected, "missing": missing, "restarts": restarts, "crashes": crashes}
	}
	return res
}

// ordCompare — живые в PostgreSQL документы со старым вектором в Qdrant
// (stale) или без точки (missing) и удалённые в PostgreSQL, но живые в
// Qdrant (resurrected).
func ordCompare(c *pgx.Conn, q *qdrant.Client, coll string) (stale, resurrected, missing int) {
	src := map[int][]float32{}
	rows, err := c.Query(ctx, "SELECT id, emb FROM ord_src")
	must(err)
	for rows.Next() {
		var id int
		var v pgvector.Vector
		must(rows.Scan(&id, &v))
		src[id] = v.Slice()
	}
	must(rows.Err())
	ids := make([]*qdrant.PointId, 0, ordDocs)
	for id := 0; id < ordDocs; id++ {
		ids = append(ids, qdrant.NewIDNum(uint64(id)))
	}
	pts, err := q.Get(ctx, &qdrant.GetPoints{CollectionName: coll, Ids: ids, WithVectors: qdrant.NewWithVectors(true)})
	must(err)
	seen := map[int]bool{}
	for _, p := range pts {
		id := int(p.GetId().GetNum())
		seen[id] = true
		qv := p.GetVectors().GetVector().GetDense().GetData()
		if len(qv) != vec.Dim {
			panic("Qdrant вернул вектор не той длины")
		}
		want, alive := src[id]
		switch {
		case !alive:
			resurrected++
		case vec.Cosine(qv, want) < 0.9999:
			stale++
		}
	}
	for id := range src {
		if !seen[id] {
			missing++
		}
	}
	return
}
