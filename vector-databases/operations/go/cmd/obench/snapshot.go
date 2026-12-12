package main

import (
	"bytes"
	"fmt"
	"io"
	"net/http"
	"time"
)

// snapshotQdrant — снапшот коллекции docs_v1 (gRPC) и восстановление из
// него в новую коллекцию restored (REST: recover по пути файла снапшота на
// узле). Индекс восстанавливается из снапшота, без перестройки.
func snapshotQdrant() map[string]any {
	c := qc()
	t := time.Now()
	s, err := c.CreateSnapshot(ctx, "docs_v1")
	must(err)
	created := time.Since(t)
	if ok, _ := c.CollectionExists(ctx, "restored"); ok {
		must(c.DeleteCollection(ctx, "restored"))
	}
	body := fmt.Sprintf(`{"location": "file:///qdrant/snapshots/docs_v1/%s"}`, s.GetName())
	req, err := http.NewRequest(http.MethodPut, "http://qdrant:6333/collections/restored/snapshots/recover?wait=true",
		bytes.NewBufferString(body))
	must(err)
	req.Header.Set("Content-Type", "application/json")
	t = time.Now()
	resp, err := (&http.Client{Timeout: 30 * time.Minute}).Do(req)
	must(err)
	b, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != 200 {
		must(fmt.Errorf("recover: %d %s", resp.StatusCode, b))
	}
	qready(c, "restored")
	restored := time.Since(t)
	return map[string]any{"cmd": "snapshot", "name": s.GetName(), "bytes": s.GetSize(),
		"create_s": round(created.Seconds(), 1), "restore_s": round(restored.Seconds(), 1)}
}
