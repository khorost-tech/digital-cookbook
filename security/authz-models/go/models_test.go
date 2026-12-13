package main

import "testing"

// Эталон сценариев согласован с expected.json: 9 сценариев, разрешённых 4.
func TestScenarioTable(t *testing.T) {
	allow := 0
	for _, s := range scenarios {
		if s.Want {
			allow++
		}
	}
	if len(scenarios) != 9 || allow != 4 {
		t.Fatalf("сценариев %d, разрешённых %d", len(scenarios), allow)
	}
}

// Неизвестное действие все модели отклоняют.
func TestDefaultDeny(t *testing.T) {
	ts := rebacTuples()
	r := Request{Subject: "carol", Action: "export_all", Note: "n4", Hour: 12}
	if rbac(r) || abac(r) || rebac(ts, r) || rebacCondition(ts, r) {
		t.Fatal("неизвестное действие разрешено")
	}
}

// Неизвестный субъект или ресурс отклоняют все модели (раньше ABAC пускал пустые структуры).
func TestUnknownDenied(t *testing.T) {
	ts := rebacTuples()
	for _, r := range unknown {
		if rbac(r) || abac(r) || abacWith(abacSharedRules, r) || rebac(ts, r) || rebacCondition(ts, r) {
			t.Fatalf("%s разрешён", r.Name)
		}
	}
}
