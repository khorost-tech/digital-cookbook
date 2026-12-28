// zanzibar — права как граф отношений на SpiceDB и OpenFGA. Печатает одну строку JSON:
// для каждой проверки — {"actual": ...}; поля с «~» (время, счёт попыток) — рядом с actual.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"slices"
	"strings"
	"time"

	v1 "github.com/authzed/authzed-go/proto/authzed/api/v1"
	openfga "github.com/openfga/go-sdk"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

func must(err error) {
	if err != nil {
		panic(err)
	}
}

func split(m map[string]any) map[string]any {
	actual, row := map[string]any{}, map[string]any{}
	for k, v := range m {
		if strings.HasSuffix(k, "~") {
			row[k] = v
		} else {
			actual[k] = v
		}
	}
	row["actual"] = actual
	return row
}

func waitUp(ctx context.Context, sp *spice) (bool, bool) {
	spOK, fgaOK := false, false
	for i := 0; i < 150 && !(spOK && fgaOK); i++ {
		if !spOK {
			// любой ответ сервера, кроме «недоступен», — сервер поднят (до схемы ReadSchema отвечает NotFound)
			_, err := sp.c.ReadSchema(ctx, &v1.ReadSchemaRequest{})
			spOK = status.Code(err) != codes.Unavailable
		}
		if !fgaOK {
			if r, err := http.Get("http://openfga:8080/healthz"); err == nil {
				r.Body.Close()
				fgaOK = r.StatusCode == 200
			}
		}
		if !(spOK && fgaOK) {
			time.Sleep(200 * time.Millisecond)
		}
	}
	return spOK, fgaOK
}

func main() {
	ctx := context.Background()
	sp := newSpice()
	spOK, fgaOK := waitUp(ctx, sp)
	_, err := sp.c.WriteSchema(ctx, &v1.WriteSchemaRequest{Schema: file("spicedb.zed")})
	must(err)

	// --- модель: малые данные ---
	small := smallTuples()
	sp.write(ctx, small, v1.RelationshipUpdate_OPERATION_TOUCH)
	fs := newOpenFGA(ctx, "small")
	fs.write(ctx, small, false)
	g := newGraph(small)
	checks, refAllow, spAgree, fgaAgree := 0, 0, 0, 0
	for _, u := range smallUsers {
		for _, d := range smallDocs {
			for _, p := range []string{"view", "edit"} {
				want := g.perm("document:"+d, p)[u]
				checks++
				if want {
					refAllow++
				}
				if sp.check(ctx, u, p, "document:"+d, full()) == want {
					spAgree++
				}
				if fs.check(ctx, u, p, "document:"+d, openfga.CONSISTENCYPREFERENCE_HIGHER_CONSISTENCY) == want {
					fgaAgree++
				}
			}
		}
	}

	// --- согласованность после отзыва ---
	cons := consistencyAxis(ctx, sp, fs)

	// --- масштаб: обратный индекс и материализация ---
	scaled := scaledTuples()
	sp.write(ctx, scaled, v1.RelationshipUpdate_OPERATION_TOUCH)
	fl := newOpenFGA(ctx, "scaled")
	fl.write(ctx, scaled, false)
	lookup := lookupAxis(ctx, sp, fl, len(scaled))
	mat := materializationAxis(ctx, sp, scaled)
	removal := groupRemovalAxis(ctx, sp)

	out := map[string]any{
		"controls":        split(map[string]any{"spicedb_up": spOK, "openfga_up": fgaOK, "checks": checks, "reference_allow": refAllow}),
		"model":           split(map[string]any{"spicedb": map[string]any{"agree": spAgree, "of": checks}, "openfga": map[string]any{"agree": fgaAgree, "of": checks}}),
		"lookup":          split(lookup),
		"consistency":     split(cons),
		"materialization": split(mat),
		"group_removal":   split(removal),
	}
	b, err := json.Marshal(out)
	must(err)
	fmt.Println(string(b))
}

// consistencyAxis — dave теряет viewer на d2; проверка сразу после удаления.
func consistencyAxis(ctx context.Context, sp *spice, fs *openFGA) map[string]any {
	const trials = 10
	t := Tuple{"document:d2", "viewer", "user:dave"}
	stale := map[string]int{"minimize_latency": 0, "at_least_as_fresh": 0, "fully_consistent": 0, "openfga_minimize_latency": 0}
	// хранилище содержимого приложения: версия документа и ZedToken, не старше которого её можно показывать
	type version struct {
		text  string
		token *v1.ZedToken
	}
	content := map[string]version{}
	leakedMin, leakedTok := 0, 0
	for i := 0; i < trials; i++ {
		// вернуть доступ и дождаться, пока квантованная ревизия (5 с) его увидит
		sp.write(ctx, []Tuple{t}, v1.RelationshipUpdate_OPERATION_TOUCH)
		if i > 0 { // OpenFGA не пишет существующий кортеж; в первой попытке он есть с начальной загрузки
			fs.write(ctx, []Tuple{t}, false)
		}
		time.Sleep(6 * time.Second)
		if !sp.check(ctx, "dave", "view", "document:d2", minimize()) {
			panic("до отзыва minimize_latency должен видеть доступ")
		}
		tok := sp.write(ctx, []Tuple{t}, v1.RelationshipUpdate_OPERATION_DELETE)
		fs.write(ctx, []Tuple{t}, true)
		if sp.check(ctx, "dave", "view", "document:d2", minimize()) {
			stale["minimize_latency"]++
		}
		if sp.check(ctx, "dave", "view", "document:d2", fresh(tok)) {
			stale["at_least_as_fresh"]++
		}
		if sp.check(ctx, "dave", "view", "document:d2", full()) {
			stale["fully_consistent"]++
		}
		if fs.check(ctx, "dave", "view", "document:d2", openfga.CONSISTENCYPREFERENCE_MINIMIZE_LATENCY) {
			stale["openfga_minimize_latency"]++
		}
		// автор после отзыва пишет новую версию и сохраняет с ней токен отзыва;
		// читатель dave получает версию, только если проверка разрешает
		content["d2"] = version{fmt.Sprintf("версия %d после отзыва", i+1), tok}
		v := content["d2"]
		if sp.check(ctx, "dave", "view", "document:d2", minimize()) && v.text != "" {
			leakedMin++
		}
		if sp.check(ctx, "dave", "view", "document:d2", fresh(v.token)) {
			leakedTok++
		}
	}
	return map[string]any{"trials": trials, "minimize_latency_stale_at_least_half": stale["minimize_latency"]*2 >= trials,
		"at_least_as_fresh_stale": stale["at_least_as_fresh"], "fully_consistent_stale": stale["fully_consistent"],
		"openfga_minimize_latency_stale":            stale["openfga_minimize_latency"],
		"new_content_leaked_minimize_at_least_half": leakedMin*2 >= trials,
		"new_content_leaked_with_stored_token":      leakedTok,
		"stale_counts~":                             stale, "new_content_leaked~": map[string]int{"minimize_latency": leakedMin, "stored_token": leakedTok}}
}

func lookupAxis(ctx context.Context, sp *spice, fl *openFGA, tuples int) map[string]any {
	t0 := time.Now()
	ids := sp.lookup(ctx, "luke", "view", "document")
	lookupMs := time.Since(t0).Milliseconds()

	t1 := time.Now()
	objs := fl.listObjects(ctx, "luke", "view", "document")
	listMs := time.Since(t1).Milliseconds()

	t2 := time.Now()
	var allowed []string
	for d := 0; d < 2000; d++ {
		id := fmt.Sprintf("d%04d", d)
		if sp.check(ctx, "luke", "view", "document:"+id, full()) {
			allowed = append(allowed, id)
		}
	}
	checkMs := time.Since(t2).Milliseconds()

	norm := func(xs []string) []string {
		out := make([]string, len(xs))
		for i, x := range xs {
			out[i] = strings.TrimPrefix(x, "document:")
		}
		slices.Sort(out)
		return out
	}
	same := slices.Equal(norm(ids), norm(allowed)) && slices.Equal(norm(objs), norm(allowed))
	return map[string]any{"tuples": tuples, "spicedb_lookup": len(ids), "openfga_list_objects": len(objs),
		"check_all_allowed": len(allowed), "same_set": same, "lookup_faster_than_check_all": lookupMs < checkMs,
		"lookup_ms~": lookupMs, "openfga_list_ms~": listMs, "check_all_ms~": checkMs}
}

// materializationAxis — сколько строк занял бы список доступа «документ — кто читает»
// и что меняет один новый участник группы.
func materializationAxis(ctx context.Context, sp *spice, ts []Tuple) map[string]any {
	entries := func(ts []Tuple) int {
		g, n := newGraph(ts), 0
		for d := 0; d < 2000; d++ {
			n += len(g.perm(fmt.Sprintf("document:d%04d", d), "view"))
		}
		return n
	}
	before := entries(ts)
	add := Tuple{"group:staff", "member", "user:m50"}
	after := entries(append(slices.Clone(ts), add))
	sp.write(ctx, []Tuple{add}, v1.RelationshipUpdate_OPERATION_TOUCH)
	return map[string]any{"tuples": len(ts), "materialized_view_entries": before, "add_member_tuples": 1,
		"add_member_view_entries": after - before, "new_member_lookup": len(sp.lookup(ctx, "m50", "view", "document"))}
}

// groupRemovalAxis — участника удаляют из группы staff, которая редактирует папку big:
// сразу после удаления LookupResources с квантованной ревизией и с токеном удаления.
func groupRemovalAxis(ctx context.Context, sp *spice) map[string]any {
	time.Sleep(6 * time.Second) // участники видны и в квантованной ревизии
	staleTrials, withToken, before := 0, 0, 0
	counts := []int{}
	for i := 0; i < 3; i++ {
		user := fmt.Sprintf("m%02d", i)
		before = len(sp.lookup(ctx, user, "view", "document"))
		sp.lookupWith(ctx, user, "view", "document", minimize()) // запрос перед удалением, как в живом сервисе
		tok := sp.write(ctx, []Tuple{{"group:staff", "member", "user:" + user}}, v1.RelationshipUpdate_OPERATION_DELETE)
		n := len(sp.lookupWith(ctx, user, "view", "document", minimize()))
		if n == before {
			staleTrials++
		}
		withToken += len(sp.lookupWith(ctx, user, "view", "document", fresh(tok)))
		counts = append(counts, n)
	}
	return map[string]any{"trials": 3, "documents_before": before, "minimize_latency_stale_at_least_two": staleTrials >= 2,
		"with_token_documents": withToken, "minimize_latency_counts~": counts}
}
