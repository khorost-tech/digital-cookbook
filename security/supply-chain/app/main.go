// orders — демо-сервис стенда security/supply-chain: его образ сканируют,
// подписывают и проверяют. Зависимости настоящие (pgx, uuid), чтобы в
// бинарнике было что каталогизировать.
package main

import (
	"context"
	"fmt"
	"net/http"
	"os"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
)

func main() {
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(w, "orders %s\n", uuid.NewString())
	})
	http.HandleFunc("/db", func(w http.ResponseWriter, r *http.Request) {
		conn, err := pgx.Connect(context.Background(), os.Getenv("DATABASE_URL"))
		if err != nil {
			http.Error(w, err.Error(), http.StatusServiceUnavailable)
			return
		}
		defer conn.Close(context.Background())
		fmt.Fprintln(w, "ok")
	})
	if len(os.Args) > 1 && os.Args[1] == "version" {
		fmt.Println("orders 1.0.0")
		return
	}
	http.ListenAndServe(":8080", nil)
}
