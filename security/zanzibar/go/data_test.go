package main

import "testing"

// Эталон согласован с expected.json: 30 проверок, 12 разрешено; масштаб — 2162 кортежа.
func TestReference(t *testing.T) {
	g, allow := newGraph(smallTuples()), 0
	for _, u := range smallUsers {
		for _, d := range smallDocs {
			for _, p := range []string{"view", "edit"} {
				if g.perm("document:"+d, p)[u] {
					allow++
				}
			}
		}
	}
	if allow != 12 || len(scaledTuples()) != 2162 {
		t.Fatalf("разрешено %d, кортежей %d", allow, len(scaledTuples()))
	}
}
