package main

import "testing"

// Корпус и эталон совпадают с описанием в expected.json: 160 запросов, 20 разрешено.
func TestCorpus(t *testing.T) {
	allow := 0
	for _, r := range corpus() {
		if reference(r, roles) {
			allow++
		}
	}
	if len(corpus()) != 160 || allow != 20 {
		t.Fatalf("корпус %d, разрешено %d", len(corpus()), allow)
	}
}
