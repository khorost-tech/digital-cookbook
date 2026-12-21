package main

// Корпус запросов, эталон и одна политика на трёх движках. Данные — те же,
// что в стенде security/authz-models: арендаторы, роли, отделы, владельцы.

import (
	"bytes"
	"context"
	"embed"
	"encoding/json"
	"fmt"
	"net/http"
	"time"

	"github.com/casbin/casbin/v3"
	"github.com/cedar-policy/cedar-go"
	"github.com/cedar-policy/cedar-go/types"
	"github.com/open-policy-agent/opa/v1/rego"
	"github.com/open-policy-agent/opa/v1/storage/inmem"
)

//go:embed policy
var policyFS embed.FS

func file(name string) string {
	b, err := policyFS.ReadFile("policy/" + name)
	must(err)
	return string(b)
}

type User struct{ ID, Tenant, Dept string }
type Note struct{ ID, Owner, Tenant, Dept string }

var users = []User{{"alice", "t1", "sales"}, {"bob", "t1", "support"}, {"carol", "t2", "ops"}, {"dave", "t1", "sales"}}
var notes = []Note{{"n1", "alice", "t1", "sales"}, {"n2", "bob", "t1", "sales"}, {"n3", "bob", "t1", "support"},
	{"n4", "carol", "t2", "ops"}, {"n5", "carol", "t2", "ops"}}
var roles = map[string]string{"alice": "editor", "bob": "viewer", "carol": "admin"}

type Req struct {
	User   User
	Note   Note
	Action string
	Hour   int
}

func corpus() []Req {
	var rs []Req
	for _, u := range users {
		for _, n := range notes {
			for _, a := range []string{"read", "edit", "delete", "export_all"} {
				for _, h := range []int{12, 23} {
					rs = append(rs, Req{u, n, a, h})
				}
			}
		}
	}
	return rs
}

// reference — бизнес-правило, записанное кодом напрямую; с ним сверяются движки.
func reference(r Req, roles map[string]string) bool {
	if r.User.Tenant != r.Note.Tenant || (r.Action == "edit" && (r.Hour < 9 || r.Hour >= 19)) {
		return false
	}
	role := roles[r.User.ID]
	switch r.Action {
	case "read":
		return r.Note.Owner == r.User.ID || role == "admin"
	case "edit":
		return r.Note.Owner == r.User.ID || (role == "editor" && r.User.Dept == r.Note.Dept)
	case "delete":
		return role == "admin"
	}
	return false
}

func opaInput(r Req) map[string]any {
	return map[string]any{
		"subject":  map[string]any{"id": r.User.ID, "tenant": r.User.Tenant, "dept": r.User.Dept},
		"resource": map[string]any{"id": r.Note.ID, "owner": r.Note.Owner, "tenant": r.Note.Tenant, "dept": r.Note.Dept},
		"action":   r.Action, "hour": r.Hour,
	}
}

// --- OPA в процессе ---

func rolesData(roles map[string]string) map[string]any {
	m := map[string]any{}
	for k, v := range roles {
		m[k] = v
	}
	return map[string]any{"roles": m}
}

func opaSDK(module string, opts ...func(*rego.Rego)) (func(Req) (bool, error), error) {
	ctx := context.Background()
	args := append([]func(*rego.Rego){rego.Query("data.notes.allow"), rego.Module("notes.rego", module),
		rego.Store(inmem.NewFromObject(rolesData(roles)))}, opts...)
	pq, err := rego.New(args...).PrepareForEval(ctx)
	if err != nil {
		return nil, err
	}
	return func(r Req) (bool, error) {
		rs, err := pq.Eval(ctx, rego.EvalInput(opaInput(r)))
		if err != nil || len(rs) == 0 {
			return false, err
		}
		b, _ := rs[0].Expressions[0].Value.(bool)
		return b, nil
	}, nil
}

// --- OPA-сервер по HTTP ---

var httpClient = &http.Client{Timeout: 200 * time.Millisecond}

func opaHTTP(base string) func(Req) (bool, error) {
	return func(r Req) (bool, error) {
		body, _ := json.Marshal(map[string]any{"input": opaInput(r)})
		resp, err := httpClient.Post(base+"/v1/data/notes/allow", "application/json", bytes.NewReader(body))
		if err != nil {
			return false, err
		}
		defer resp.Body.Close()
		var out struct {
			Result *bool `json:"result"`
		}
		if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
			return false, err
		}
		if resp.StatusCode != 200 || out.Result == nil {
			return false, fmt.Errorf("OPA: статус %d, результата нет", resp.StatusCode)
		}
		return *out.Result, nil
	}
}

func opaPut(base, path, contentType, body string) {
	req, err := http.NewRequest("PUT", base+path, bytes.NewBufferString(body))
	must(err)
	req.Header.Set("Content-Type", contentType)
	resp, err := (&http.Client{Timeout: 5 * time.Second}).Do(req)
	must(err)
	resp.Body.Close()
	if resp.StatusCode >= 300 {
		panic(fmt.Sprintf("PUT %s: %d", path, resp.StatusCode))
	}
}

// --- Casbin ---

func casbinEngine(model string) func(Req) (bool, error) {
	e, err := casbin.NewEnforcer("policy/"+model, "policy/policy.csv")
	must(err)
	return func(r Req) (bool, error) { return e.Enforce(r.User, r.Note, r.Action, r.Hour) }
}

// --- Cedar ---

func cedarEntities() types.EntityMap {
	em := types.EntityMap{}
	for _, role := range []string{"admin", "editor", "viewer"} {
		uid := types.NewEntityUID("Role", types.String(role))
		em[uid] = types.Entity{UID: uid}
	}
	for _, u := range users {
		uid := types.NewEntityUID("User", types.String(u.ID))
		var parents []types.EntityUID
		if role, ok := roles[u.ID]; ok {
			parents = append(parents, types.NewEntityUID("Role", types.String(role)))
		}
		em[uid] = types.Entity{UID: uid, Parents: types.NewEntityUIDSet(parents...),
			Attributes: types.NewRecord(types.RecordMap{"tenant": types.String(u.Tenant), "dept": types.String(u.Dept)})}
	}
	for _, n := range notes {
		uid := types.NewEntityUID("Note", types.String(n.ID))
		em[uid] = types.Entity{UID: uid, Attributes: types.NewRecord(types.RecordMap{
			"owner": types.NewEntityUID("User", types.String(n.Owner)), "tenant": types.String(n.Tenant), "dept": types.String(n.Dept)})}
	}
	return em
}

func cedarPolicies(name string) *cedar.PolicySet {
	ps, err := cedar.NewPolicySetFromBytes(name, []byte(file(name)))
	must(err)
	return ps
}

// cedarEngine возвращает и число запросов, по которым диагностика содержит ошибки.
// Ошибка вычисления политики — ошибка решения: Cedar пропускает такую политику
// (forbid в том числе), и PEP должен об этом узнать, а не получить чистый Allow.
func cedarEngine(ps *cedar.PolicySet) (func(Req) (bool, error), *int) {
	return cedarEngineOn(ps, cedarEntities())
}

func cedarEngineOn(ps *cedar.PolicySet, em types.EntityMap) (func(Req) (bool, error), *int) {
	withErrors := new(int)
	return func(r Req) (bool, error) {
		d, diag := ps.IsAuthorized(em, cedar.Request{
			Principal: types.NewEntityUID("User", types.String(r.User.ID)),
			Action:    types.NewEntityUID("Action", types.String(r.Action)),
			Resource:  types.NewEntityUID("Note", types.String(r.Note.ID)),
			Context:   types.NewRecord(types.RecordMap{"hour": types.Long(r.Hour)}),
		})
		if len(diag.Errors) > 0 {
			*withErrors++
			return d == cedar.Allow, fmt.Errorf("Cedar: ошибка вычисления политики: %v", diag.Errors[0])
		}
		return d == cedar.Allow, nil
	}, withErrors
}
