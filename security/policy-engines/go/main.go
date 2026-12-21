// policy-engines — одна политика на OPA, Casbin и Cedar. Печатает одну строку JSON:
// для каждой проверки — {"actual": ...}; поля с «~» (время) выносятся рядом с actual.
package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"strings"
	"time"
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

func main() {
	bs := &bundleServer{}
	bs.set(roles)
	go func() { must(http.ListenAndServe(":8080", bs)) }()

	// OPA-сервер для push: политика и роли загружаются по REST
	up := false
	for i := 0; i < 100 && !up; i++ {
		if resp, err := http.Get(opaPush + "/health"); err == nil {
			resp.Body.Close()
			up = resp.StatusCode == 200
		}
		if !up {
			time.Sleep(200 * time.Millisecond)
		}
	}
	opaPut(opaPush, "/v1/policies/notes", "text/plain", file("notes.rego"))
	pushRoles(roles)
	// OPA-сервер с bundle: ждём, пока он скачает первую ревизию
	loaded := false
	for i := 0; i < 150 && !loaded; i++ {
		if d, err := opaHTTP(opaBundle)(probeReq); err == nil && d {
			loaded = true
		} else {
			time.Sleep(200 * time.Millisecond)
		}
	}

	sdk, err := opaSDK(file("notes.rego"))
	must(err)
	srv := opaHTTP(opaPush)
	cas := casbinEngine("model.conf")
	ced, _ := cedarEngine(cedarPolicies("notes.cedar"))
	refAllow := 0
	for _, r := range corpus() {
		if reference(r, roles) {
			refAllow++
		}
	}

	out := map[string]any{
		"controls":       split(map[string]any{"corpus": len(corpus()), "reference_allow": refAllow, "opa_server_up": up, "bundle_loaded": loaded}),
		"equivalence":    split(equivalenceAxis(sdk, srv, cas, ced)),
		"latency":        split(latencyAxis(map[string]func(Req) (bool, error){"opa_sdk": sdk, "casbin": cas, "cedar": ced, "opa_server": srv})),
		"freshness":      split(freshnessAxis(bs)),
		"failure":        split(failureAxis()),
		"authoring":      split(authoringAxis()),
		"input_contract": split(inputContractAxis()),
	}
	b, err := json.Marshal(out)
	must(err)
	fmt.Println(string(b))
}
