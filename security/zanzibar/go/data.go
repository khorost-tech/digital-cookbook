package main

// Кортежи «объект#отношение@субъект» и эталон: обход тех же отношений
// обычным кодом, независимо от SpiceDB и OpenFGA.

import (
	"embed"
	"fmt"
	"strings"
)

//go:embed schema
var schemaFS embed.FS

func file(name string) string {
	b, err := schemaFS.ReadFile("schema/" + name)
	must(err)
	return string(b)
}

// Tuple: Object = "document:d1", Relation = "parent", Subject = "folder:sub" или "group:eng#member".
type Tuple struct{ Object, Relation, Subject string }

func smallTuples() []Tuple {
	return []Tuple{
		{"group:eng", "member", "user:bob"},
		{"group:eng", "member", "user:erin"},
		{"folder:root", "owner", "user:alice"},
		{"folder:sub", "parent", "folder:root"},
		{"folder:sub", "editor", "group:eng#member"},
		{"document:d1", "parent", "folder:sub"},
		{"document:d2", "parent", "folder:root"},
		{"document:d2", "viewer", "user:dave"},
		{"document:d3", "owner", "user:carol"},
		{"document:d3", "viewer", "user:erin"},
	}
}

var smallUsers = []string{"alice", "bob", "carol", "dave", "erin"}
var smallDocs = []string{"d1", "d2", "d3"}

// scaledTuples — 100 папок по 20 документов под big; группа staff из 50 человек
// редактирует big; luke редактирует 10 папок. Идентификаторы не пересекаются с малыми данными.
func scaledTuples() []Tuple {
	ts := []Tuple{{"folder:big", "owner", "user:alice"}, {"folder:big", "editor", "group:staff#member"}}
	for i := 0; i < 50; i++ {
		ts = append(ts, Tuple{"group:staff", "member", fmt.Sprintf("user:m%02d", i)})
	}
	for f := 0; f < 100; f++ {
		ts = append(ts, Tuple{fmt.Sprintf("folder:f%02d", f), "parent", "folder:big"})
		if f < 10 {
			ts = append(ts, Tuple{fmt.Sprintf("folder:f%02d", f), "editor", "user:luke"})
		}
	}
	for d := 0; d < 2000; d++ {
		ts = append(ts, Tuple{fmt.Sprintf("document:d%04d", d), "parent", fmt.Sprintf("folder:f%02d", d/20)})
	}
	return ts
}

// graph — эталонный вычислитель прав по тем же правилам, что в схеме.
type graph struct {
	rel map[string]map[string][]string // объект → отношение → субъекты
}

func newGraph(ts []Tuple) *graph {
	g := &graph{rel: map[string]map[string][]string{}}
	for _, t := range ts {
		if g.rel[t.Object] == nil {
			g.rel[t.Object] = map[string][]string{}
		}
		g.rel[t.Object][t.Relation] = append(g.rel[t.Object][t.Relation], t.Subject)
	}
	return g
}

// users — пользователи, прямо или через group#member указанные в отношении.
func (g *graph) users(object, relation string) map[string]bool {
	out := map[string]bool{}
	for _, s := range g.rel[object][relation] {
		if u, ok := strings.CutPrefix(s, "user:"); ok {
			out[u] = true
			continue
		}
		if grp, ok := strings.CutSuffix(s, "#member"); ok {
			for u := range g.users(grp, "member") {
				out[u] = true
			}
		}
	}
	return out
}

// perm: edit = owner + editor + parent->edit; view = viewer + edit + parent->view.
func (g *graph) perm(object, p string) map[string]bool {
	out := map[string]bool{}
	add := func(m map[string]bool) {
		for k := range m {
			out[k] = true
		}
	}
	add(g.users(object, "owner"))
	add(g.users(object, "editor"))
	if p == "view" {
		add(g.users(object, "viewer"))
	}
	for _, parent := range g.rel[object]["parent"] {
		add(g.perm(parent, "edit"))
		if p == "view" {
			add(g.perm(parent, "view"))
		}
	}
	return out
}
