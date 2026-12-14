// vaultbench — настройка Vault и опыты стенда security/vault.
//
//	vaultbench init                         инициализация (1 ключ) и unseal; /out/vault-init.json
//	vaultbench setup                        движки, политики, роли
//	vaultbench kv | transit | approle       опыты осей, одна строка JSON
//	vaultbench dynamic -terminate=false     креды PostgreSQL: lease, отзыв, открытое соединение
//	vaultbench k8s-config -host … -ca … -reviewer … -jwks …   Kubernetes auth и JWT auth
//	vaultbench k8s-login -method kubernetes|jwt -jwt-file …    один вход
//	vaultbench approle-creds                role_id и secret_id для Vault Agent → /out/agent/
//	vaultbench app -file … -mode once|reread -dur 120s         приложение на кредах из файла агента
//
// Адрес Vault — VAULT_ADDR (http://vault:8200), root-токен — из /out/vault-init.json.
package main

import (
	"encoding/json"
	"flag"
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
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "команда: init | setup | kv | dynamic | transit | approle | k8s-config | k8s-login | approle-creds | app")
		os.Exit(2)
	}
	fs := flag.NewFlagSet(os.Args[1], flag.ExitOnError)
	terminate := fs.Bool("terminate", false, "revocation_statements с pg_terminate_backend")
	dbrole := fs.String("role", "", "роль db/creds (по умолчанию app или app-terminate)")
	host := fs.String("host", "", "адрес API-сервера Kubernetes")
	caFile := fs.String("ca", "", "CA API-сервера (PEM)")
	reviewer := fs.String("reviewer", "", "файл с токеном ServiceAccount для TokenReview")
	jwks := fs.String("jwks", "", "файл JWKS кластера (/openid/v1/jwks)")
	issuer := fs.String("issuer", "", "issuer токенов ServiceAccount")
	method := fs.String("method", "kubernetes", "kubernetes | jwt")
	jwtFile := fs.String("jwt-file", "", "файл с токеном ServiceAccount")
	file := fs.String("file", "/secrets/db.env", "файл кредов, который рисует агент")
	mode := fs.String("mode", "reread", "once | reread")
	dur := fs.Duration("dur", 120*time.Second, "длительность работы приложения")
	must(fs.Parse(os.Args[2:]))

	var out map[string]any
	switch os.Args[1] {
	case "init":
		out = cmdInit()
	case "setup":
		out = cmdSetup()
	case "kv":
		out = cmdKV()
	case "dynamic":
		out = cmdDynamic(*terminate, *dbrole)
	case "dynamic-nogrant":
		out = cmdNoGrant()
	case "dynamic-emergency":
		out = cmdEmergency(*terminate)
	case "transit":
		out = cmdTransit()
	case "approle":
		out = cmdAppRole()
	case "k8s-config":
		out = cmdK8sConfig(*host, *caFile, *reviewer, *jwks, *issuer)
	case "k8s-login":
		out = cmdK8sLogin(*method, *jwtFile)
	case "approle-creds":
		out = cmdAgentCreds()
	case "app":
		out = cmdApp(*file, *mode, *dur)
	default:
		fmt.Fprintln(os.Stderr, "неизвестная команда", os.Args[1])
		os.Exit(2)
	}
	b, err := json.Marshal(out)
	must(err)
	fmt.Println(string(b))
}
