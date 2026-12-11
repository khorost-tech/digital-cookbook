// Клиент опытов статьи 02: транзакции YDB.
//
// Каждая команда печатает одну строку JSON с сырыми величинами; решения «совпало / не совпало»
// принимает scripts/run-checks.py. Клиент запускается в сетевом пространстве узла
// (compose: network_mode service:ydb), поэтому адрес — localhost.
//
//	txclient modes                  — какие режимы транзакций принимает сервер
//	txclient tli                    — конфликт интерактивной транзакции с чужой записью
//	txclient skew serializable      — write skew: два дежурных врача
//	txclient counter snapshot       — счётчик под конкуренцией, без повторов и с повторами
//	txclient transfer               — переводы между шардами и сумма балансов
//	txclient order                  — запись в два шарда двумя транзакциями одновременно
//	txclient planning               — какие транзакции проходят через координатор
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"math/rand"
	"net/http"
	"os"
	"sync"
	"sync/atomic"
	"time"

	"github.com/ydb-platform/ydb-go-sdk/v3"
	"github.com/ydb-platform/ydb-go-sdk/v3/query"
)

const (
	dsn      = "grpc://localhost:2136/local"
	counters = "http://localhost:8765/counters/counters=coordinator/json"
)

var db *ydb.Driver

func main() {
	ctx := context.Background()
	var err error
	if db, err = ydb.Open(ctx, dsn, ydb.WithSessionPoolSizeLimit(64)); err != nil {
		fail(err)
	}
	defer db.Close(ctx)
	var out any
	switch arg(1) {
	case "modes":
		out = modes(ctx)
	case "tli":
		out = tli(ctx)
	case "skew":
		out = skew(ctx, arg(2))
	case "counter":
		out = counter(ctx, arg(2))
	case "transfer":
		out = transfer(ctx)
	case "order":
		out = order(ctx)
	case "planning":
		out = planning(ctx)
	case "tablets":
		out = tablets(ctx, arg(2))
	default:
		fail(fmt.Errorf("неизвестная команда %q", arg(1)))
	}
	b, _ := json.Marshal(out)
	fmt.Println(string(b))
}

func arg(i int) string {
	if len(os.Args) > i {
		return os.Args[i]
	}
	return ""
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}

func must(err error) {
	if err != nil {
		fail(err)
	}
}

// settings — режим изоляции по имени из командной строки.
func settings(mode string) query.TransactionSettings {
	if mode == "snapshot" {
		return query.TxSettings(query.WithSnapshotReadWrite())
	}
	return query.TxSettings(query.WithSerializableReadWrite())
}

// exec — одиночный запрос в своей транзакции (неявной, с коммитом), с повторами SDK.
func exec(ctx context.Context, sql string, p ...any) error {
	return db.Query().Exec(ctx, sql, opts(p)...)
}

// counted — то же, что exec, но считает попытки: повторы SDK видны как лишние вызовы.
func counted(ctx context.Context, n *atomic.Int64, sql string, p ...any) error {
	return db.Query().Do(ctx, func(ctx context.Context, s query.Session) error {
		n.Add(1)
		return s.Exec(ctx, sql, opts(p)...)
	})
}

func opts(p []any) []query.ExecuteOption {
	if len(p) == 0 {
		return nil
	}
	b := ydb.ParamsBuilder()
	for i := 0; i+1 < len(p); i += 2 {
		name := p[i].(string)
		switch v := p[i+1].(type) {
		case uint64:
			b = b.Param(name).Uint64(v)
		case int64:
			b = b.Param(name).Int64(v)
		case string:
			b = b.Param(name).Text(v)
		}
	}
	return []query.ExecuteOption{query.WithParameters(b.Build())}
}

// one — значение Int64/Uint64 из первой строки результата.
func one(ctx context.Context, e query.Executor, sql string, p ...any) (int64, error) {
	row, err := e.QueryRow(ctx, sql, opts(p)...)
	if err != nil {
		return 0, err
	}
	var v int64
	if err := row.Scan(&v); err != nil {
		var u uint64
		if err2 := row.Scan(&u); err2 != nil {
			return 0, err
		}
		v = int64(u)
	}
	return v, nil
}

// begin — открытая интерактивная транзакция на отдельной сессии. Сессию держит горутина
// до вызова release: так две транзакции живут одновременно и управляются по шагам.
type open struct {
	tx      query.Transaction
	release func()
}

func begin(ctx context.Context, mode string) (*open, error) {
	ready := make(chan error, 1)
	done := make(chan struct{})
	o := &open{}
	go func() {
		_ = db.Query().Do(ctx, func(ctx context.Context, s query.Session) error {
			tx, err := s.Begin(ctx, settings(mode))
			if err != nil {
				ready <- err
				return nil // без повторов: ошибку разбирает вызывающий
			}
			o.tx = tx
			ready <- nil
			<-done
			return nil
		})
	}()
	o.release = func() { close(done) }
	if err := <-ready; err != nil {
		return nil, err
	}
	return o, nil
}

// verdict — как закончилась операция: ok, tli (Transaction locks invalidated, код 2001),
// aborted (ABORTED без TLI) или error.
func verdict(err error) string {
	switch {
	case err == nil:
		return "ok"
	case ydb.IsOperationErrorTransactionLocksInvalidated(err):
		return "tli"
	case ydb.IsOperationError(err, 400070): // StatusIds.ABORTED
		return "aborted"
	default:
		return "error"
	}
}

func msg(err error) string {
	if err == nil {
		return ""
	}
	s := err.Error()
	if len(s) > 300 {
		s = s[:300]
	}
	return s
}

// ---------- modes ----------

func modes(ctx context.Context) map[string]string {
	res := map[string]string{}
	for _, mode := range []string{"serializable", "snapshot"} {
		o, err := begin(ctx, mode)
		if err == nil {
			_, err = one(ctx, o.tx, "SELECT 1")
			if err == nil {
				err = o.tx.CommitTx(ctx)
			}
			o.release()
		}
		res[mode] = verdict(err) + " " + msg(err)
	}
	return res
}

// ---------- tli ----------

func resetKV(ctx context.Context) {
	must(exec(ctx, "UPSERT INTO kv (k, v) VALUES (1, 0), (2, 0)"))
}

type tliCase struct {
	A       string  `json:"a"` // исход коммита A
	AErr    string  `json:"a_err"`
	B       string  `json:"b"`         // исход чужой записи B
	BWhileA bool    `json:"b_while_a"` // B завершилась, пока A открыта
	Final   []int64 `json:"final"`     // v для k = 1, 2 после обеих
}

// tliRun: A открывается, выполняет first; затем (если concurrent) B пишет k=1 отдельной
// транзакцией; затем A выполняет second и коммитится.
func tliRun(ctx context.Context, first, second string, concurrent bool) tliCase {
	resetKV(ctx)
	c := tliCase{B: "none"}
	o, err := begin(ctx, "serializable")
	must(err)
	defer o.release()
	if first != "" {
		if err = o.tx.Exec(ctx, first); err != nil {
			c.A, c.AErr = verdict(err), msg(err)
		}
	}
	if concurrent {
		bctx, cancel := context.WithTimeout(ctx, 20*time.Second)
		err := exec(bctx, "UPDATE kv SET v = 10 WHERE k = 1")
		cancel()
		c.B = verdict(err)
		c.BWhileA = err == nil // A ещё не закоммичена: B не ждала её
	}
	if c.A == "" && second != "" {
		if err = o.tx.Exec(ctx, second); err != nil {
			c.A, c.AErr = verdict(err), msg(err)
		}
	}
	if c.A == "" {
		err = o.tx.CommitTx(ctx)
		c.A, c.AErr = verdict(err), msg(err)
	}
	for _, k := range []uint64{1, 2} {
		v, err := one(ctx, db.Query(), "SELECT v FROM kv WHERE k = $k", "$k", k)
		must(err)
		c.Final = append(c.Final, v)
	}
	return c
}

func tli(ctx context.Context) map[string]tliCase {
	must(exec(ctx, "DROP TABLE IF EXISTS kv"))
	must(exec(ctx, "CREATE TABLE kv (k Uint64, v Int64, PRIMARY KEY (k))"))
	read := "SELECT v FROM kv WHERE k = 1"
	return map[string]tliCase{
		// A прочитала k=1, B изменила k=1, A пишет k=2 и коммитится
		"read_then_concurrent_write": tliRun(ctx, read, "UPSERT INTO kv (k, v) VALUES (2, 1)", true),
		// контроль: то же без B
		"read_no_concurrent_write": tliRun(ctx, read, "UPSERT INTO kv (k, v) VALUES (2, 1)", false),
		// A пишет k=1 вслепую, без чтения; B изменила k=1 раньше коммита A
		"blind_write": tliRun(ctx, "", "UPSERT INTO kv (k, v) VALUES (1, 100)", true),
		// A выполнила UPDATE v = v + 1 (запись с чтением), B изменила k=1, A коммитится
		"update_reads": tliRun(ctx, "UPDATE kv SET v = v + 1 WHERE k = 1", "", true),
		// B изменила k=1 после BEGIN, но до первого запроса A: снимок ещё не взят
		"begin_then_write": tliRun(ctx, "", "UPDATE kv SET v = v + 1 WHERE k = 1", true),
	}
}

// ---------- skew ----------

func skew(ctx context.Context, mode string) map[string]any {
	must(exec(ctx, "DROP TABLE IF EXISTS oncall"))
	must(exec(ctx, "CREATE TABLE oncall (doctor Utf8, on_duty Bool, PRIMARY KEY (doctor))"))
	must(exec(ctx, `UPSERT INTO oncall (doctor, on_duty) VALUES ("alice", true), ("bob", true)`))
	count := "SELECT COUNT(*) FROM oncall WHERE on_duty"
	a, err := begin(ctx, mode)
	must(err)
	defer a.release()
	b, err := begin(ctx, mode)
	must(err)
	defer b.release()
	// обе читают, что дежурят двое, и каждая снимает с дежурства «своего» врача
	seenA, errA := one(ctx, a.tx, count)
	seenB, errB := one(ctx, b.tx, count)
	if errA == nil {
		errA = a.tx.Exec(ctx, `UPDATE oncall SET on_duty = false WHERE doctor = "alice"`)
	}
	if errB == nil {
		errB = b.tx.Exec(ctx, `UPDATE oncall SET on_duty = false WHERE doctor = "bob"`)
	}
	if errA == nil {
		errA = a.tx.CommitTx(ctx)
	}
	if errB == nil {
		errB = b.tx.CommitTx(ctx)
	}
	after, err := one(ctx, db.Query(), count)
	must(err)
	return map[string]any{"mode": mode, "seen_a": seenA, "seen_b": seenB, "a": verdict(errA), "b": verdict(errB),
		"a_err": msg(errA), "b_err": msg(errB), "on_duty_after": after}
}

// ---------- counter ----------

const (
	workers  = 16
	attempts = 25
)

// counter: workers горутин по attempts раз читают значение и записывают значение + 1.
// Без повторов — каждая попытка одна транзакция, ошибка считается; с повторами — DoTx SDK.
func counter(ctx context.Context, mode string) map[string]any {
	res := map[string]any{"mode": mode, "workers": workers, "attempts": attempts}
	for _, retry := range []bool{false, true} {
		must(exec(ctx, "DROP TABLE IF EXISTS ctr"))
		must(exec(ctx, "CREATE TABLE ctr (k Uint64, v Int64, PRIMARY KEY (k))"))
		must(exec(ctx, "UPSERT INTO ctr (k, v) VALUES (1, 0)"))
		var mu sync.Mutex
		outcomes := map[string]int{}
		var calls atomic.Int64
		var wg sync.WaitGroup
		for w := 0; w < workers; w++ {
			wg.Add(1)
			go func() {
				defer wg.Done()
				for i := 0; i < attempts; i++ {
					var err error
					if retry {
						err = db.Query().DoTx(ctx, func(ctx context.Context, tx query.TxActor) error {
							calls.Add(1)
							return increment(ctx, tx)
						}, query.WithTxSettings(settings(mode)))
					} else {
						calls.Add(1)
						err = once(ctx, mode)
					}
					mu.Lock()
					outcomes[verdict(err)]++
					mu.Unlock()
				}
			}()
		}
		wg.Wait()
		final, err := one(ctx, db.Query(), "SELECT v FROM ctr WHERE k = 1")
		must(err)
		key := "no_retry"
		if retry {
			key = "retry"
		}
		res[key] = map[string]any{"outcomes": outcomes, "calls": calls.Load(), "final": final}
	}
	return res
}

func increment(ctx context.Context, tx query.TxActor) error {
	v, err := one(ctx, tx, "SELECT v FROM ctr WHERE k = 1")
	if err != nil {
		return err
	}
	return tx.Exec(ctx, "UPDATE ctr SET v = $v WHERE k = 1", opts([]any{"$v", v + 1})...)
}

func once(ctx context.Context, mode string) error {
	o, err := begin(ctx, mode)
	if err != nil {
		return err
	}
	defer o.release()
	if err = increment(ctx, o.tx); err != nil {
		_ = o.tx.Rollback(ctx)
		return err
	}
	return o.tx.CommitTx(ctx)
}

// ---------- transfer ----------

const (
	accounts = 400 // счетов, по 100 в каждой из четырёх партиций
	balance  = 1000
)

// key — ключ счёта i: равномерно по всему Uint64, чтобы UNIFORM_PARTITIONS = 4 разложил
// по 100 счетов в каждую партицию; quarter(i) — номер партиции.
func key(i int) uint64  { return uint64(i) * (^uint64(0) / accounts) }
func quarter(i int) int { return i / (accounts / 4) }

func transfer(ctx context.Context) map[string]any {
	must(exec(ctx, "DROP TABLE IF EXISTS acc"))
	must(exec(ctx, "CREATE TABLE acc (id Uint64, balance Int64, PRIMARY KEY (id)) "+
		"WITH (UNIFORM_PARTITIONS = 4, AUTO_PARTITIONING_BY_SIZE = DISABLED, AUTO_PARTITIONING_BY_LOAD = DISABLED)"))
	for i := 0; i < accounts; i++ {
		must(exec(ctx, "UPSERT INTO acc (id, balance) VALUES ($id, $b)", "$id", key(i), "$b", int64(balance)))
	}
	total := int64(accounts * balance)
	stop := make(chan struct{})
	var wg sync.WaitGroup
	// переводы: всегда между разными партициями
	var done atomic.Int64
	var wwg sync.WaitGroup
	for w := 0; w < 8; w++ {
		wwg.Add(1)
		go func(seed int64) {
			defer wwg.Done()
			rnd := rand.New(rand.NewSource(seed))
			for t := 0; t < 50; t++ {
				a := rnd.Intn(accounts)
				b := rnd.Intn(accounts)
				for quarter(b) == quarter(a) {
					b = rnd.Intn(accounts)
				}
				x := int64(1 + rnd.Intn(10))
				err := db.Query().DoTx(ctx, func(ctx context.Context, tx query.TxActor) error {
					if _, err := one(ctx, tx, "SELECT balance FROM acc WHERE id = $a", "$a", key(a)); err != nil {
						return err
					}
					return tx.Exec(ctx, "UPDATE acc SET balance = balance - $x WHERE id = $a; "+
						"UPDATE acc SET balance = balance + $x WHERE id = $b;",
						opts([]any{"$a", key(a), "$b", key(b), "$x", x})...)
				})
				must(err)
				done.Add(1)
			}
		}(int64(w))
	}
	// читатель 1: сумма одним запросом — одна транзакция
	var whole []int64
	wg.Add(1)
	go func() {
		defer wg.Done()
		for {
			select {
			case <-stop:
				return
			default:
			}
			s, err := one(ctx, db.Query(), "SELECT SUM(balance) FROM acc")
			must(err)
			whole = append(whole, s)
		}
	}()
	// читатель 2 (контроль): сумма по партициям четырьмя отдельными транзакциями
	var split []int64
	wg.Add(1)
	go func() {
		defer wg.Done()
		for {
			select {
			case <-stop:
				return
			default:
			}
			var s int64
			for q := 0; q < 4; q++ {
				lo, hi := key(q*accounts/4), key((q+1)*accounts/4-1)
				v, err := one(ctx, db.Query(), "SELECT SUM(balance) FROM acc WHERE id BETWEEN $lo AND $hi",
					"$lo", lo, "$hi", hi)
				must(err)
				s += v
			}
			split = append(split, s)
		}
	}()
	wwg.Wait()
	close(stop)
	wg.Wait()
	final, err := one(ctx, db.Query(), "SELECT SUM(balance) FROM acc")
	must(err)
	parts := settled(ctx, "acc")
	return map[string]any{"total": total, "transfers": done.Load(),
		"whole_reads": len(whole), "whole_off": countOff(whole, total),
		"split_reads": len(split), "split_off": countOff(split, total),
		"final": final, "tablets": parts}
}

func countOff(sums []int64, total int64) int {
	n := 0
	for _, s := range sums {
		if s != total {
			n++
		}
	}
	return n
}

// ---------- order ----------

const rounds = 200

// order: две записи одновременно пишут свою метку в x (первая партиция) и y (вторая).
// Одной транзакцией на оба ключа — метки x и y должны совпасть; двумя отдельными
// транзакциями (контроль) — могут разойтись.
func order(ctx context.Context) map[string]any {
	must(exec(ctx, "DROP TABLE IF EXISTS pair"))
	must(exec(ctx, "CREATE TABLE pair (k Uint64, tag Utf8, PRIMARY KEY (k)) "+
		"WITH (UNIFORM_PARTITIONS = 2, AUTO_PARTITIONING_BY_SIZE = DISABLED, AUTO_PARTITIONING_BY_LOAD = DISABLED)"))
	x, y := uint64(1), ^uint64(0)-1
	res := map[string]any{}
	for _, atomicWrite := range []bool{true, false} {
		mixed, overlapped, errs := 0, 0, 0
		var tries atomic.Int64
		writes := 0
		for r := 0; r < rounds; r++ {
			must(exec(ctx, `UPSERT INTO pair (k, tag) VALUES ($x, "-"), ($y, "-")`, "$x", x, "$y", y))
			var wg sync.WaitGroup
			start := make(chan struct{})
			var spans [2][2]time.Time
			var failed atomic.Int64
			for i, tag := range []string{"A", "B"} {
				wg.Add(1)
				go func(i int, tag string) {
					defer wg.Done()
					first, second := x, y
					if i == 1 {
						first, second = y, x // встречный порядок ключей
					}
					<-start
					spans[i][0] = time.Now()
					var err error
					if atomicWrite {
						err = counted(ctx, &tries, "UPSERT INTO pair (k, tag) VALUES ($a, $t), ($b, $t)",
							"$a", first, "$b", second, "$t", tag)
					} else {
						err = counted(ctx, &tries, "UPSERT INTO pair (k, tag) VALUES ($a, $t)", "$a", first, "$t", tag)
						if err == nil {
							err = counted(ctx, &tries, "UPSERT INTO pair (k, tag) VALUES ($a, $t)", "$a", second, "$t", tag)
						}
					}
					spans[i][1] = time.Now()
					if err != nil {
						failed.Add(1)
					}
				}(i, tag)
			}
			close(start)
			wg.Wait()
			errs += int(failed.Load())
			if atomicWrite {
				writes += 2
			} else {
				writes += 4
			}
			if spans[0][0].Before(spans[1][1]) && spans[1][0].Before(spans[0][1]) {
				overlapped++
			}
			tags := map[uint64]string{}
			for _, k := range []uint64{x, y} {
				row, err := db.Query().QueryRow(ctx, "SELECT tag FROM pair WHERE k = $k", opts([]any{"$k", k})...)
				must(err)
				var t string
				must(row.Scan(&t))
				tags[k] = t
			}
			if tags[x] != tags[y] {
				mixed++
			}
		}
		name := "two_transactions"
		if atomicWrite {
			name = "one_transaction"
		}
		res[name] = map[string]int{"rounds": rounds, "mixed": mixed, "overlapped": overlapped, "errors": errs,
			"writes": writes, "attempts": int(tries.Load())}
	}
	res["tablets"] = settled(ctx, "pair")
	return res
}

// ---------- planning ----------

// planned — счётчик TxPlanned координатора: сколько транзакций он поставил в план.
func planned() int64 {
	resp, err := http.Get(counters)
	must(err)
	defer resp.Body.Close()
	var body struct {
		Sensors []struct {
			Labels map[string]string `json:"labels"`
			Value  int64             `json:"value"`
		} `json:"sensors"`
	}
	must(json.NewDecoder(resp.Body).Decode(&body))
	var n int64
	for _, s := range body.Sensors {
		if s.Labels["sensor"] == "TxPlanned" {
			n += s.Value
		}
	}
	return n
}

const batch = 50

func planning(ctx context.Context) map[string]any {
	must(exec(ctx, "DROP TABLE IF EXISTS pair"))
	must(exec(ctx, "CREATE TABLE pair (k Uint64, tag Utf8, PRIMARY KEY (k)) "+
		"WITH (UNIFORM_PARTITIONS = 2, AUTO_PARTITIONING_BY_SIZE = DISABLED, AUTO_PARTITIONING_BY_LOAD = DISABLED)"))
	x, y := uint64(1), ^uint64(0)-1
	must(exec(ctx, `UPSERT INTO pair (k, tag) VALUES ($x, "-"), ($y, "-")`, "$x", x, "$y", y))
	time.Sleep(5 * time.Second) // схема и первая запись — вне замера
	measure := func(step func(i int) error) int64 {
		before := planned()
		for i := 0; i < batch; i++ {
			must(step(i))
		}
		time.Sleep(2 * time.Second)
		return planned() - before
	}
	interactive := func(write uint64) func(int) error {
		return func(i int) error {
			o, err := begin(ctx, "serializable")
			if err != nil {
				return err
			}
			defer o.release()
			if _, err = o.tx.QueryResultSet(ctx, "SELECT tag FROM pair WHERE k = $k", opts([]any{"$k", x})...); err != nil {
				return err
			}
			if err = o.tx.Exec(ctx, "UPSERT INTO pair (k, tag) VALUES ($k, $t)", opts([]any{"$k", write, "$t", fmt.Sprint(i)})...); err != nil {
				return err
			}
			return o.tx.CommitTx(ctx)
		}
	}
	return map[string]any{
		"batch": batch,
		"idle":  measure(func(int) error { time.Sleep(100 * time.Millisecond); return nil }),
		"single_shard_write": measure(func(i int) error {
			return exec(ctx, "UPSERT INTO pair (k, tag) VALUES ($k, $t)", "$k", x, "$t", fmt.Sprint(i))
		}),
		"multi_shard_write": measure(func(i int) error {
			return exec(ctx, "UPSERT INTO pair (k, tag) VALUES ($x, $t), ($y, $t)", "$x", x, "$y", y, "$t", fmt.Sprint(i))
		}),
		"multi_shard_read": measure(func(int) error {
			_, err := one(ctx, db.Query(), "SELECT COUNT(*) FROM pair")
			return err
		}),
		"interactive_same_shard":  measure(interactive(x)),
		"interactive_cross_shard": measure(interactive(y)),
	}
}

// tablets — таблетки DataShard таблицы по .sys/partition_stats: число строк и различных TabletId.
func tablets(ctx context.Context, table string) map[string]int64 {
	path := "/local/" + table
	rows, err := one(ctx, db.Query(), "SELECT COUNT(*) FROM `.sys/partition_stats` WHERE Path = $p", "$p", path)
	must(err)
	distinct, err := one(ctx, db.Query(), "SELECT COUNT(DISTINCT TabletId) FROM `.sys/partition_stats` WHERE Path = $p", "$p", path)
	must(err)
	return map[string]int64{"rows": rows, "distinct": distinct}
}

// settled — число таблеток таблицы, когда статистика партиций устоялась: строк столько же,
// сколько различных TabletId, и два опроса подряд дают одно и то же (статистика приходит с задержкой).
func settled(ctx context.Context, table string) map[string]int64 {
	var last map[string]int64
	for i := 0; i < 60; i++ {
		t := tablets(ctx, table)
		if t["rows"] > 0 && t["rows"] == t["distinct"] && last != nil && last["rows"] == t["rows"] {
			return t
		}
		last = t
		time.Sleep(5 * time.Second)
	}
	return last
}
