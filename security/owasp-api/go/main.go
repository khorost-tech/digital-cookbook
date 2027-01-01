package main

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"sort"
	"strconv"
	"strings"
)

type Note struct{ ID, Owner, Title string }
type Request struct {
	Title string `json:"title"`
}
type Response struct {
	ID    string `json:"id"`
	Title string `json:"title"`
}
type API struct {
	notes  map[string]Note
	mux    *http.ServeMux
	routes map[string]bool
}

func NewAPI() *API {
	a := &API{notes: map[string]Note{"a": {"a", "alice", "first"}, "b": {"b", "bob", "second"}}, mux: http.NewServeMux(), routes: map[string]bool{}}
	for _, m := range []string{"GET", "PATCH", "DELETE"} {
		p := m + " /notes/{id}"
		a.routes[p] = true
		a.mux.HandleFunc(p, a.object)
	}
	a.routes["GET /notes"] = true
	a.mux.HandleFunc("GET /notes", a.page)
	return a
}
func (a *API) object(w http.ResponseWriter, r *http.Request) {
	// X-Test-Subject is a fixture identity, never a production authentication mechanism.
	user := r.Header.Get("X-Test-Subject")
	if user == "" {
		w.WriteHeader(401)
		return
	}
	n, ok := a.notes[r.PathValue("id")]
	if !ok || n.Owner != user {
		w.WriteHeader(404)
		return
	}
	switch r.Method {
	case "PATCH":
		r.Body = http.MaxBytesReader(w, r.Body, 256)
		dec := json.NewDecoder(r.Body)
		dec.DisallowUnknownFields()
		var input Request
		if err := dec.Decode(&input); err != nil {
			if _, ok := err.(*http.MaxBytesError); ok {
				w.WriteHeader(413)
			} else {
				w.WriteHeader(400)
			}
			return
		}
		if err := dec.Decode(new(any)); err != io.EOF {
			w.WriteHeader(400)
			return
		}
		if input.Title == "" {
			w.WriteHeader(400)
			return
		}
		n.Title = input.Title
		a.notes[n.ID] = n
	case "DELETE":
		delete(a.notes, n.ID)
	}
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(Response{n.ID, n.Title})
}
func (a *API) page(w http.ResponseWriter, r *http.Request) {
	user := r.Header.Get("X-Test-Subject")
	if user == "" {
		w.WriteHeader(401)
		return
	}
	limit := 2
	if raw := r.URL.Query().Get("limit"); raw != "" {
		var err error
		limit, err = strconv.Atoi(raw)
		if err != nil || limit < 1 || limit > 2 {
			w.WriteHeader(400)
			return
		}
	}
	result := []Response{}
	ids := []string{}
	for id := range a.notes {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	for _, id := range ids {
		n := a.notes[id]
		if n.Owner == user && len(result) < limit {
			result = append(result, Response{n.ID, n.Title})
		}
	}
	json.NewEncoder(w).Encode(result)
}
func probe(a *API, m, id, user, body string) *httptest.ResponseRecorder {
	r := httptest.NewRequest(m, id, strings.NewReader(body))
	r.Header.Set("X-Test-Subject", user)
	w := httptest.NewRecorder()
	a.mux.ServeHTTP(w, r)
	return w
}
func main() {
	out := map[string]any{}
	a := NewAPI()
	out["controls"] = map[string]any{"actual": map[string]any{"own": probe(a, "GET", "/notes/a", "alice", "").Code, "foreign": probe(a, "GET", "/notes/a", "bob", "").Code, "anonymous": probe(a, "GET", "/notes/a", "", "").Code}}
	cases, bad, changes := 0, 0, 0
	for _, m := range objectMethods() {
		for _, u := range []string{"alice", "bob", ""} {
			for _, id := range []string{"a", "b"} {
				a := NewAPI()
				before := fmt.Sprint(a.notes)
				w := probe(a, m, "/notes/"+id, u, `{"title":"updated"}`)
				want := 200
				if u == "" {
					want = 401
				} else if aOwner := map[string]string{"a": "alice", "b": "bob"}[id]; u != aOwner {
					want = 404
				}
				cases++
				if w.Code != want {
					bad++
				}
				if want != 200 && before != fmt.Sprint(a.notes) {
					changes++
				}
			}
		}
	}
	out["authorization_matrix"] = map[string]any{"actual": map[string]any{"cases": cases, "mismatches": bad, "foreign_changes": changes}}
	a = NewAPI()
	extra := probe(a, "PATCH", "/notes/a", "alice", `{"title":"new","owner":"bob"}`).Code
	second := probe(a, "PATCH", "/notes/a", "alice", `{"title":"new"} {}`).Code
	valid := probe(a, "PATCH", "/notes/a", "alice", `{"title":"new"}`).Code
	out["input_allowlist"] = map[string]any{"actual": map[string]any{"extra_fields": extra, "second_document": second, "valid": valid, "owner_unchanged": a.notes["a"].Owner == "alice"}}
	var dto map[string]any
	json.Unmarshal(probe(a, "GET", "/notes/a", "alice", "").Body.Bytes(), &dto)
	fields := []string{}
	for k := range dto {
		fields = append(fields, k)
	}
	sort.Strings(fields)
	out["output_allowlist"] = map[string]any{"actual": fields}
	// у Alice заметок больше предела страницы, у Bob — своя: видно и обрезку, и чужие объекты
	a.notes["c"] = Note{"c", "alice", "third"}
	a.notes["d"] = Note{"d", "alice", "fourth"}
	owned := 0
	for _, n := range a.notes {
		if n.Owner == "alice" {
			owned++
		}
	}
	var page []Response
	good := probe(a, "GET", "/notes?limit=2", "alice", "")
	json.Unmarshal(good.Body.Bytes(), &page)
	onlyOwn := true
	for _, n := range page {
		onlyOwn = onlyOwn && a.notes[n.ID].Owner == "alice"
	}
	out["pagination"] = map[string]any{"actual": map[string]any{"zero": probe(a, "GET", "/notes?limit=0", "alice", "").Code, "negative": probe(a, "GET", "/notes?limit=-1", "alice", "").Code, "over": probe(a, "GET", "/notes?limit=3", "alice", "").Code, "valid": good.Code, "owned": owned, "returned": len(page), "only_own": onlyOwn}}
	out["body_limit"] = map[string]any{"actual": map[string]any{"large": probe(a, "PATCH", "/notes/a", "alice", `{"title":"`+strings.Repeat("a", 300)+`"}`).Code, "small": probe(a, "PATCH", "/notes/a", "alice", `{"title":"normal"}`).Code}}
	var spec struct{ Paths map[string]map[string]any }
	b, err := os.ReadFile("openapi.json")
	if err != nil {
		panic(err)
	}
	if err = json.Unmarshal(b, &spec); err != nil {
		panic(err)
	}
	operations := map[string]bool{}
	for p, methods := range spec.Paths {
		for m := range methods {
			if m == "parameters" {
				continue
			}
			operations[strings.ToUpper(m)+" "+p] = true
		}
	}
	missingSpec, missingRouter := []string{}, []string{}
	for r := range a.routes {
		if !operations[r] {
			missingSpec = append(missingSpec, r)
		}
	}
	for r := range operations {
		if !a.routes[r] {
			missingRouter = append(missingRouter, r)
		}
	}
	sort.Strings(missingSpec)
	sort.Strings(missingRouter)
	out["inventory"] = map[string]any{"actual": map[string]any{"missing_in_spec": missingSpec, "missing_in_router": missingRouter, "operations": len(operations)}}
	json.NewEncoder(os.Stdout).Encode(out)
}

func objectMethods() []string {
	b, err := os.ReadFile("openapi.json")
	if err != nil {
		panic(err)
	}
	var spec struct {
		Paths map[string]map[string]json.RawMessage
	}
	if err = json.Unmarshal(b, &spec); err != nil {
		panic(err)
	}
	methods := []string{}
	for m := range spec.Paths["/notes/{id}"] {
		if m == "parameters" {
			continue
		}
		methods = append(methods, strings.ToUpper(m))
	}
	sort.Strings(methods)
	return methods
}
