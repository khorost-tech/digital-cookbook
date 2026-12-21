package main

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"sort"
	"sync"
	"time"

	"github.com/cedar-policy/cedar-go/types"
	internalast "github.com/cedar-policy/cedar-go/x/exp/ast"
	"github.com/cedar-policy/cedar-go/x/exp/schema"
	"github.com/cedar-policy/cedar-go/x/exp/schema/validate"
	"github.com/open-policy-agent/opa/v1/ast"
	"github.com/open-policy-agent/opa/v1/rego"
	"github.com/open-policy-agent/opa/v1/storage/inmem"
)

const (
	opaPush   = "http://opa-push:8181"
	opaBundle = "http://opa-bundle:8181"
)

// carol удаляет n4: разрешено, пока у carol роль admin.
var probeReq = Req{users[2], notes[3], "delete", 12}

func agree(decide func(Req) (bool, error)) (ok int, errs int) {
	for _, r := range corpus() {
		d, err := decide(r)
		if err != nil {
			errs++
		}
		if d == reference(r, roles) && err == nil {
			ok++
		}
	}
	return
}

func equivalenceAxis(sdk, srv, cas, ced func(Req) (bool, error)) map[string]any {
	out := map[string]any{}
	for name, f := range map[string]func(Req) (bool, error){"opa_sdk": sdk, "opa_server": srv, "casbin": cas, "cedar": ced} {
		ok, _ := agree(f)
		out[name] = map[string]any{"agree": ok, "of": len(corpus())}
	}
	return out
}

func percentiles(ds []time.Duration) (p50, p99 float64) {
	sort.Slice(ds, func(i, j int) bool { return ds[i] < ds[j] })
	us := func(d time.Duration) float64 { return float64(d.Nanoseconds()) / 1000 }
	return us(ds[len(ds)/2]), us(ds[len(ds)*99/100])
}

func latencyAxis(engines map[string]func(Req) (bool, error)) map[string]any {
	const n = 2000
	cs := corpus()
	p50s, p99s := map[string]float64{}, map[string]float64{}
	for name, f := range engines {
		for i := 0; i < 200; i++ { // прогрев
			f(cs[i%len(cs)])
		}
		ds := make([]time.Duration, n)
		for i := range ds {
			t := time.Now()
			f(cs[i%len(cs)])
			ds[i] = time.Since(t)
		}
		p50s[name], p99s[name] = percentiles(ds)
	}
	maxLib := 0.0
	for _, k := range []string{"opa_sdk", "casbin", "cedar"} {
		if p50s[k] > maxLib {
			maxLib = p50s[k]
		}
	}
	return map[string]any{"libraries_p50_under_200us": maxLib < 200, "library_faster_than_http": maxLib < p50s["opa_server"],
		"p50_us~": p50s, "p99_us~": p99s}
}

// waitFlip опрашивает решение по probeReq каждые step, пока оно не станет false; время — от start.
func waitFlip(decide func(Req) (bool, error), start time.Time, step, limit time.Duration) float64 {
	for time.Since(start) < limit {
		if d, err := decide(probeReq); err == nil && !d {
			return float64(time.Since(start).Milliseconds())
		}
		time.Sleep(step)
	}
	return -1
}

// --- bundle-сервер: отдаёт политику и роли; revoke меняет роли и ревизию ---

type bundleServer struct {
	mu   sync.Mutex
	tgz  []byte
	rev  int
	down bool // источник недоступен: отвечает 503
}

func (b *bundleServer) set(roles map[string]string) {
	b.mu.Lock()
	defer b.mu.Unlock()
	b.rev++
	var buf bytes.Buffer
	gz := gzip.NewWriter(&buf)
	tw := tar.NewWriter(gz)
	data, _ := json.Marshal(rolesData(roles))
	manifest, _ := json.Marshal(map[string]any{"revision": fmt.Sprintf("r%d", b.rev), "roots": []string{"notes", "roles"}})
	for name, body := range map[string][]byte{"/.manifest": manifest, "/data.json": data, "/notes.rego": []byte(file("notes.rego"))} {
		must(tw.WriteHeader(&tar.Header{Name: name, Mode: 0o644, Size: int64(len(body))}))
		_, err := tw.Write(body)
		must(err)
	}
	must(tw.Close())
	must(gz.Close())
	b.tgz = buf.Bytes()
}

func (b *bundleServer) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.down {
		w.WriteHeader(http.StatusServiceUnavailable)
		return
	}
	w.Header().Set("Content-Type", "application/gzip")
	w.Write(b.tgz)
}

func without(m map[string]string, k string) map[string]string {
	c := map[string]string{}
	for kk, v := range m {
		if kk != k {
			c[kk] = v
		}
	}
	return c
}

// cachedPEP — PEP с кешем решений на ttl.
func cachedPEP(decide func(Req) (bool, error), ttl time.Duration) func(Req) (bool, error) {
	type entry struct {
		v  bool
		at time.Time
	}
	cache := map[Req]entry{}
	return func(r Req) (bool, error) {
		if e, ok := cache[r]; ok && time.Since(e.at) < ttl {
			return e.v, nil
		}
		v, err := decide(r)
		if err == nil {
			cache[r] = entry{v, time.Now()}
		}
		return v, err
	}
}

// restoreBundle — вернуть роль carol в bundle и дождаться, пока OPA её загрузит.
func restoreBundle(bs *bundleServer, bundle func(Req) (bool, error)) {
	bs.set(roles)
	for start := time.Now(); time.Since(start) < 15*time.Second; time.Sleep(50 * time.Millisecond) {
		if d, err := bundle(probeReq); err == nil && d {
			return
		}
	}
	panic("bundle с ролью carol не загрузился")
}

func pushRoles(m map[string]string) {
	b, _ := json.Marshal(m)
	opaPut(opaPush, "/v1/data/roles", "application/json", string(b))
}

func freshnessAxis(bs *bundleServer) map[string]any {
	srv := opaHTTP(opaPush)
	bundle := opaHTTP(opaBundle)
	// bundle: опрос 2–4 с
	t0 := time.Now()
	bs.set(without(roles, "carol"))
	bundleMs := waitFlip(bundle, t0, 50*time.Millisecond, 15*time.Second)
	// push
	pushRoles(roles)
	t1 := time.Now()
	pushRoles(without(roles, "carol"))
	pushMs := waitFlip(srv, t1, 10*time.Millisecond, 5*time.Second)
	// кеш решений на 3 с перед тем же сервером
	pushRoles(roles)
	pep := cachedPEP(srv, 3*time.Second)
	if d, _ := pep(probeReq); !d {
		panic("кеш: до отзыва решение должно быть «можно»")
	}
	t2 := time.Now()
	pushRoles(without(roles, "carol"))
	cacheMs := waitFlip(pep, t2, 50*time.Millisecond, 10*time.Second)
	pushRoles(roles)

	// источник bundle недоступен после отзыва: OPA продолжает решать по последней загруженной ревизии
	restoreBundle(bs, bundle)
	bs.mu.Lock()
	bs.down = true
	bs.mu.Unlock()
	bs.set(without(roles, "carol"))
	time.Sleep(6 * time.Second) // больше максимального интервала опроса 4 с
	staleWhileDown, _ := bundle(probeReq)
	bs.mu.Lock()
	bs.down = false
	bs.mu.Unlock()
	recoverMs := waitFlip(bundle, time.Now(), 50*time.Millisecond, 15*time.Second)

	// кеш решений на 3 с перед opa-bundle: задержки складываются
	restoreBundle(bs, bundle)
	cached := cachedPEP(bundle, 3*time.Second)
	cached(probeReq)
	t3 := time.Now()
	bs.set(without(roles, "carol"))
	var directMs, cachedMs float64 = -1, -1
	for time.Since(t3) < 20*time.Second && (directMs < 0 || cachedMs < 0) {
		if d, err := bundle(probeReq); err == nil && !d && directMs < 0 {
			directMs = float64(time.Since(t3).Milliseconds())
		}
		if d, err := cached(probeReq); err == nil && !d && cachedMs < 0 {
			cachedMs = float64(time.Since(t3).Milliseconds())
		}
		time.Sleep(50 * time.Millisecond)
	}
	restoreBundle(bs, bundle)
	return map[string]any{
		"bundle_flip_within_poll":    bundleMs > 0 && bundleMs <= 5000,
		"push_flip_within_200ms":     pushMs >= 0 && pushMs <= 200,
		"cache_flip_at_ttl":          cacheMs >= 2000 && cacheMs <= 3300,
		"source_down_serves_stale":   staleWhileDown,
		"recovers_after_source_back": recoverMs > 0 && recoverMs <= 5000,
		"bundle_plus_cache_adds_up":  directMs > 0 && cachedMs > directMs && cachedMs <= directMs+3300,
		"flip_ms~": map[string]float64{"bundle": bundleMs, "push": pushMs, "cache": cacheMs, "after_source_back": recoverMs,
			"bundle_direct": directMs, "bundle_with_cache": cachedMs},
	}
}

// --- отказ PDP ---

func pep(decide func(Req) (bool, error), failOpen bool) func(Req) (bool, error) {
	return func(r Req) (bool, error) {
		d, err := decide(r)
		if err != nil {
			return failOpen, err
		}
		return d, nil
	}
}

func failureAxis() map[string]any {
	down := opaHTTP("http://127.0.0.1:1") // порт закрыт: соединение отклонено сразу
	row := func(failOpen bool) map[string]any {
		allowed, legitDenied, forbiddenAllowed, errs := 0, 0, 0, 0
		for _, r := range corpus() {
			d, err := pep(down, failOpen)(r)
			if err != nil {
				errs++
			}
			want := reference(r, roles)
			if d {
				allowed++
			}
			if want && !d {
				legitDenied++
			}
			if !want && d {
				forbiddenAllowed++
			}
		}
		m := map[string]any{"allowed": allowed, "errors": errs}
		if failOpen {
			m["forbidden_allowed"] = forbiddenAllowed
		} else {
			m["legit_denied"] = legitDenied
		}
		return m
	}
	// PDP принимает соединение и молчит
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	must(err)
	go func() {
		for {
			c, err := ln.Accept()
			if err != nil {
				return
			}
			go func() { time.Sleep(10 * time.Second); c.Close() }()
		}
	}()
	defer ln.Close()
	hang := opaHTTP("http://" + ln.Addr().String())
	bounded, ms := true, []float64{}
	for i := 0; i < 20; i++ {
		t := time.Now()
		pep(hang, false)(corpus()[i])
		d := time.Since(t)
		ms = append(ms, float64(d.Milliseconds()))
		bounded = bounded && d >= 200*time.Millisecond && d <= 400*time.Millisecond
	}
	return map[string]any{"closed": row(false), "open": row(true), "hang_bounded_by_timeout": bounded, "decide_ms~": ms}
}

// --- опечатка в политике ---

func mismatches(decide func(Req) (bool, error)) (bad, crossTenant int) {
	for _, r := range corpus() {
		d, _ := decide(r)
		if d != reference(r, roles) {
			bad++
			if d && r.User.Tenant != r.Note.Tenant {
				crossTenant++
			}
		}
	}
	return
}

func authoringAxis() map[string]any {
	out := map[string]any{}
	typo, err := opaSDK(file("notes_typo.rego"))
	compiled := err == nil
	m := map[string]any{"compiled": compiled}
	if compiled {
		m["mismatches"], m["cross_tenant_allowed"] = mismatches(typo)
	}
	out["rego_typo"] = m

	// та же политика с JSON-схемой input: схема под корнем schema — глобальная схема input,
	// как у opa check --schema с одним файлом
	var sch any
	must(json.Unmarshal([]byte(file("input.schema.json")), &sch))
	ss := ast.NewSchemaSet()
	ss.Put(ast.SchemaRootRef, sch)
	_, err = opaSDK(file("notes_typo.rego"), rego.Schemas(ss))
	out["rego_typo_schema"] = map[string]any{"compiled": err == nil}
	out["rego_typo_schema_error~"] = fmt.Sprint(err)
	_, err = opaSDK(file("notes.rego"), rego.Schemas(ss)) // контроль: правильная политика со схемой
	out["rego_schema_control"] = map[string]any{"compiled": err == nil}

	ced, withErrors := cedarEngine(cedarPolicies("notes_typo.cedar"))
	bad, cross := mismatches(ced)
	out["cedar_typo"] = map[string]any{"mismatches": bad, "cross_tenant_allowed": cross, "requests_with_errors": *withErrors}

	var s schema.Schema
	must(s.UnmarshalCedar([]byte(file("notes.cedarschema"))))
	rs, err := s.Resolve()
	must(err)
	v := validate.New(rs)
	rejected := false
	var verr error
	for id, p := range cedarPolicies("notes_typo.cedar").All() {
		if e := v.Policy(string(id), (*internalast.Policy)(p.AST())); e != nil {
			rejected, verr = true, e
		}
	}
	out["cedar_typo_validated"] = map[string]any{"rejected": rejected}
	controlRejected := false // контроль: правильная политика проходит валидатор
	for id, p := range cedarPolicies("notes.cedar").All() {
		controlRejected = controlRejected || v.Policy(string(id), (*internalast.Policy)(p.AST())) != nil
	}
	out["cedar_validated_control"] = map[string]any{"rejected": controlRejected}
	out["cedar_typo_validated_error~"] = fmt.Sprint(verr)

	cas := casbinEngine("model_typo.conf")
	errs, allowed := 0, 0
	for _, r := range corpus() {
		d, err := cas(r)
		if err != nil {
			errs++
		}
		if d && err == nil {
			allowed++
		}
	}
	out["casbin_typo"] = map[string]any{"errors": errs, "allowed": allowed}
	return out
}

// --- контракт входа: обязательные атрибуты до решения ---

// validateInput — PEP проверяет, что у субъекта и ресурса есть все атрибуты, на которых
// стоят правила; схема проверяет политику при компиляции, а не фактический запрос.
func validateInput(in map[string]any) error {
	need := map[string][]string{"subject": {"id", "tenant", "dept"}, "resource": {"id", "owner", "tenant", "dept"}}
	for obj, keys := range need {
		m, _ := in[obj].(map[string]any)
		for _, k := range keys {
			if v, ok := m[k].(string); !ok || v == "" {
				return fmt.Errorf("нет атрибута %s.%s", obj, k)
			}
		}
	}
	return nil
}

// validatedPEP — PEP с проверкой входа: неполный запрос — отказ до решения.
func validatedPEP(decide func(map[string]any) (bool, error)) func(map[string]any) (bool, error) {
	return func(in map[string]any) (bool, error) {
		if err := validateInput(in); err != nil {
			return false, err
		}
		return decide(in)
	}
}

func dropAttr(in map[string]any, obj, key string) map[string]any {
	delete(in[obj].(map[string]any), key)
	return in
}

func inputContractAxis() map[string]any {
	ctx := context.Background()
	var sch any
	must(json.Unmarshal([]byte(file("input.schema.json")), &sch))
	ss := ast.NewSchemaSet()
	ss.Put(ast.SchemaRootRef, sch)
	pq, err := rego.New(rego.Query("data.notes.allow"), rego.Module("notes.rego", file("notes.rego")), rego.Schemas(ss),
		rego.Store(inmem.NewFromObject(rolesData(roles)))).PrepareForEval(ctx)
	must(err)
	opa := func(in map[string]any) (bool, error) {
		rs, err := pq.Eval(ctx, rego.EvalInput(in))
		if err != nil {
			return false, err
		}
		return len(rs) > 0 && rs[0].Expressions[0].Value == true, nil
	}
	pepOPA := validatedPEP(opa)

	// без tenant: carol (admin t2) читает n1 из t1 — эталон запрещает
	base := Req{users[2], notes[0], "read", 12}
	// разрешённый эталоном полный запрос: carol читает n4 своего арендатора
	allowed := Req{users[2], notes[3], "read", 12}
	cases := []string{"subject", "resource"}
	opaAllowed, cedarAllowed, cedarErr, casbinAllowed, cedarClosedAllowed := 0, 0, 0, 0, 0
	cas := casbinEngine("model.conf")
	for _, missing := range cases {
		if d, _ := opa(dropAttr(opaInput(base), missing, "tenant")); d {
			opaAllowed++
		}

		em := cedarEntities()
		uid := types.NewEntityUID("User", types.String(base.User.ID))
		if missing == "resource" {
			uid = types.NewEntityUID("Note", types.String(base.Note.ID))
		}
		e := em[uid]
		attrs := map[types.String]types.Value{}
		for k, v := range e.Attributes.All() {
			if k != "tenant" {
				attrs[k] = v
			}
		}
		e.Attributes = types.NewRecord(attrs)
		em[uid] = e
		ced, withErrors := cedarEngineOn(cedarPolicies("notes.cedar"), em)
		if d, _ := ced(base); d {
			cedarAllowed++
		}
		cedarErr += *withErrors
		// решение PEP считается только по возвращённому значению, независимо от ошибки
		if d, _ := pep(ced, false)(base); d {
			cedarClosedAllowed++
		}

		r := base
		if missing == "subject" {
			r.User.Tenant = ""
		} else {
			r.Note.Tenant = ""
		}
		if d, err := cas(r); d && err == nil {
			casbinAllowed++
		}
	}

	// все обязательные атрибуты по одному — на разрешённом запросе, чтобы отказ был виден
	required := map[string][]string{"subject": {"id", "tenant", "dept"}, "resource": {"id", "owner", "tenant", "dept"}}
	missingCases, pepAllowed := 0, 0
	for _, obj := range []string{"subject", "resource"} {
		for _, k := range required[obj] {
			missingCases++
			if d, _ := pepOPA(dropAttr(opaInput(allowed), obj, k)); d {
				pepAllowed++
			}
		}
	}
	// положительный контроль: полный разрешённый запрос проходит оба PEP
	opaOK, _ := pepOPA(opaInput(allowed))
	cedFull, _ := cedarEngine(cedarPolicies("notes.cedar"))
	cedOK, _ := pep(cedFull, false)(allowed)

	return map[string]any{"cases": len(cases), "opa_schema_compiled_allowed": opaAllowed, "cedar_allowed": cedarAllowed,
		"cedar_requests_with_errors": cedarErr, "casbin_allowed": casbinAllowed, "missing_attribute_cases": missingCases,
		"pep_validated_allowed": pepAllowed, "cedar_errors_fail_closed_allowed": cedarClosedAllowed,
		"complete_request_allowed": map[string]any{"opa_validated_pep": opaOK, "cedar_pep": cedOK}}
}
