// authz-models — модели прав и точки их применения на одном наборе данных.
// Печатает одну строку JSON: для каждой проверки — {"actual": ...}.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"time"
)

func must(err error) {
	if err != nil {
		panic(err)
	}
}

func main() {
	ctx := context.Background()
	start := time.Now()
	setup(ctx)
	controls, enforcement := enforcementAxis(ctx)
	tenancy := tenancyAxis(ctx)
	lp, rlsOn := leastPrivilege(ctx)
	controls["scenarios"] = len(scenarios)
	controls["rls_enabled"] = rlsOn
	out := map[string]any{
		"controls":        map[string]any{"actual": controls},
		"models":          map[string]any{"actual": modelsAxis()},
		"enforcement":     map[string]any{"actual": enforcement},
		"tenancy":         map[string]any{"actual": tenancy},
		"least_privilege": map[string]any{"actual": lp, "elapsed_us~": time.Since(start).Microseconds()},
	}
	b, err := json.Marshal(out)
	must(err)
	fmt.Fprintln(os.Stdout, string(b))
}
