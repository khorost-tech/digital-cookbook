package main

// Три модели прав на одном наборе сценариев. Эталон — бизнес-правило,
// записанное таблицей: что должно быть разрешено. Каждая модель решает
// сама, по своим данным; счёт — сколько сценариев она решила как эталон.

import (
	"slices"
	"sort"
)

type User struct {
	ID, Tenant, Role, Dept string
}

type Note struct {
	ID, Tenant, Owner, Dept string
}

type Request struct {
	Name    string
	Subject string
	Action  string
	Note    string
	Hour    int
	Want    bool
}

var users = map[string]User{
	"alice": {"alice", "t1", "editor", "sales"},
	"bob":   {"bob", "t1", "viewer", "support"},
	"carol": {"carol", "t2", "admin", "ops"},
	"dave":  {"dave", "t1", "", "sales"},
}

var notes = map[string]Note{
	"n1": {"n1", "t1", "alice", "sales"},
	"n2": {"n2", "t1", "bob", "sales"},
	"n3": {"n3", "t1", "bob", "support"},
	"n4": {"n4", "t2", "carol", "ops"},
	"n5": {"n5", "t2", "carol", "ops"},
	"n6": {"n6", "t2", "carol", "sales"}, // отдел с тем же именем, что в t1
}

// shares — кому заметка расшарена на чтение помимо владельца.
var shares = map[string][]string{"n3": {"dave"}}

var scenarios = []Request{
	{"S1", "alice", "read", "n1", 12, true},
	{"S2", "bob", "read", "n1", 12, false},
	{"S3", "alice", "edit", "n2", 12, true},
	{"S4", "dave", "read", "n3", 12, true},
	{"S5", "alice", "read", "n4", 12, false},
	{"S6", "carol", "delete", "n4", 12, true},
	{"S7", "alice", "edit", "n1", 23, false},
	{"S8", "alice", "export_all", "n1", 12, false},
	{"S9", "alice", "edit", "n6", 12, false},
}

// unknown — субъект или ресурс, которых нет в данных: любая модель обязана отказать.
var unknown = []Request{
	{"U1", "nobody", "read", "nonote", 12, false},
	{"U2", "alice", "read", "nonote", 12, false},
	{"U3", "nobody", "read", "n1", 12, false},
}

// RBAC: роль назначена пользователю в арендаторе, у роли — набор действий.
// Ни владения, ни шаринга, ни времени модель не знает.
var rolePermissions = map[string][]string{
	"viewer": {"read"},
	"editor": {"read", "edit"},
	"admin":  {"read", "edit", "delete"},
}

type assignment struct{ user, tenant, role string }

var roleAssignments = []assignment{{"alice", "t1", "editor"}, {"bob", "t1", "viewer"}, {"carol", "t2", "admin"}}

func rbac(r Request) bool {
	n, ok := notes[r.Note]
	if _, known := users[r.Subject]; !ok || !known {
		return false
	}
	for _, a := range roleAssignments {
		if a.user == r.Subject && a.tenant == n.Tenant {
			for _, p := range rolePermissions[a.role] {
				if p == r.Action {
					return true
				}
			}
		}
	}
	return false
}

// ABAC: правила над атрибутами субъекта, ресурса и контекста. Шаринга
// конкретному человеку в атрибутах нет.
type abacRule struct {
	name string
	deny bool // запрещающее правило срабатывает раньше разрешающих
	when func(u User, n Note, r Request) bool
}

var abacRules = []abacRule{
	{"другой арендатор", true, func(u User, n Note, r Request) bool { return u.Tenant != n.Tenant }},
	{"вне рабочих часов правка", true, func(u User, n Note, r Request) bool { return r.Action == "edit" && (r.Hour < 9 || r.Hour >= 19) }},
	{"чтение: владелец или admin", false, func(u User, n Note, r Request) bool {
		return r.Action == "read" && (n.Owner == u.ID || u.Role == "admin")
	}},
	{"правка: владелец или editor своего отдела", false, func(u User, n Note, r Request) bool {
		return r.Action == "edit" && (n.Owner == u.ID || (u.Role == "editor" && u.Dept == n.Dept))
	}},
	{"удаление: admin", false, func(u User, n Note, r Request) bool { return r.Action == "delete" && u.Role == "admin" }},
}

func abac(r Request) bool { return abacWith(abacRules, r) }

// abacShared — те же правила, но у ресурса есть атрибут shared_with: шаринг выражен атрибутом.
var abacSharedRules = func() []abacRule {
	rs := append([]abacRule(nil), abacRules...)
	rs[2] = abacRule{"чтение: владелец, admin или в shared_with", false, func(u User, n Note, r Request) bool {
		return r.Action == "read" && (n.Owner == u.ID || u.Role == "admin" || slices.Contains(shares[n.ID], u.ID))
	}}
	return rs
}()

// abacWith — решение по набору правил; неизвестный субъект или ресурс — отказ до правил:
// у пустых структур арендатор «совпадает», а Owner == ID.
func abacWith(rules []abacRule, r Request) bool {
	u, okU := users[r.Subject]
	n, okN := notes[r.Note]
	if !okU || !okN {
		return false
	}
	for _, rule := range rules {
		if rule.deny && rule.when(u, n, r) {
			return false
		}
	}
	for _, rule := range rules {
		if !rule.deny && rule.when(u, n, r) {
			return true
		}
	}
	return false // default deny
}

// ReBAC: права выводятся из кортежей «объект#отношение@субъект».
type tuple struct{ object, relation, subject string }

func rebacTuples() []tuple {
	var ts []tuple
	for _, id := range sortedKeys(notes) {
		n := notes[id]
		// отдел — объект внутри арендатора: одноимённые отделы разных арендаторов не сливаются
		ts = append(ts, tuple{"note:" + id, "owner", "user:" + n.Owner},
			tuple{"note:" + id, "dept", "dept:" + n.Tenant + ":" + n.Dept},
			tuple{"note:" + id, "tenant", "tenant:" + n.Tenant})
		for _, u := range shares[id] {
			ts = append(ts, tuple{"note:" + id, "viewer", "user:" + u})
		}
	}
	ts = append(ts, tuple{"tenant:t2", "admin", "user:carol"}, tuple{"dept:t1:sales", "editor", "user:alice"})
	return ts
}

func has(ts []tuple, object, relation, subject string) bool {
	for _, t := range ts {
		if t.object == object && t.relation == relation && t.subject == subject {
			return true
		}
	}
	return false
}

// via — субъект имеет relation на объекте, на который указывает object#link.
func via(ts []tuple, object, link, relation, subject string) bool {
	for _, t := range ts {
		if t.object == object && t.relation == link && has(ts, t.subject, relation, subject) {
			return true
		}
	}
	return false
}

// rebac: read = owner + viewer + tenant->admin; edit = owner + dept->editor; delete = tenant->admin.
func rebac(ts []tuple, r Request) bool {
	o, s := "note:"+r.Note, "user:"+r.Subject
	switch r.Action {
	case "read":
		return has(ts, o, "owner", s) || has(ts, o, "viewer", s) || via(ts, o, "tenant", "admin", s)
	case "edit":
		return has(ts, o, "owner", s) || via(ts, o, "dept", "editor", s)
	case "delete":
		return via(ts, o, "tenant", "admin", s)
	}
	return false
}

// rebacCondition — те же отношения плюс одно условие на контекст (как caveat в SpiceDB).
func rebacCondition(ts []tuple, r Request) bool {
	if r.Action == "edit" && (r.Hour < 9 || r.Hour >= 19) {
		return false
	}
	return rebac(ts, r)
}

func unknownDenied(decide func(Request) bool) bool {
	for _, r := range unknown {
		if decide(r) {
			return false
		}
	}
	return true
}

func score(decide func(Request) bool) (int, []string) {
	ok, wrong := 0, []string{}
	for _, s := range scenarios {
		if decide(s) == s.Want {
			ok++
		} else {
			wrong = append(wrong, s.Name)
		}
	}
	return ok, wrong
}

func modelsAxis() map[string]any {
	ts := rebacTuples()
	grants := 0
	for _, ps := range rolePermissions {
		grants += len(ps)
	}
	row := func(decide func(Request) bool, artifacts map[string]any) map[string]any {
		ok, wrong := score(decide)
		return map[string]any{"correct": ok, "of": len(scenarios), "wrong": wrong, "unknown_denied": unknownDenied(decide), "artifacts": artifacts}
	}
	return map[string]any{
		"rbac":            row(rbac, map[string]any{"role_assignments": len(roleAssignments), "role_permissions": grants}),
		"abac":            row(abac, map[string]any{"rules": len(abacRules)}),
		"abac_shared":     row(func(r Request) bool { return abacWith(abacSharedRules, r) }, map[string]any{"rules": len(abacSharedRules), "shared_attributes": len(shares)}),
		"rebac":           row(func(r Request) bool { return rebac(ts, r) }, map[string]any{"tuples": len(ts)}),
		"rebac_condition": row(func(r Request) bool { return rebacCondition(ts, r) }, map[string]any{"tuples": len(ts), "conditions": 1}),
	}
}

func sortedKeys[V any](m map[string]V) []string {
	ks := make([]string, 0, len(m))
	for k := range m {
		ks = append(ks, k)
	}
	sort.Strings(ks)
	return ks
}
