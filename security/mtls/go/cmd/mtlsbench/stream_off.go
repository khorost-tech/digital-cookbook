//go:build nogrpc

package main

// Сборка без gRPC (тег nogrpc) — для подов оси certmanager: исходник уходит
// в ConfigMap, и сборка в поде не должна тянуть модули из сети.

import "time"

func cmdGRPCServe(string, string, string, string, time.Duration, time.Duration) {
	panic("mtlsbench собран с тегом nogrpc")
}

func cmdStream(string, string, time.Duration, time.Duration) map[string]any {
	panic("mtlsbench собран с тегом nogrpc")
}
