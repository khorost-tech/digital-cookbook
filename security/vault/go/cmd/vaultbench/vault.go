package main

import (
	"encoding/json"
	"os"
	"time"

	vault "github.com/hashicorp/vault/api"
)

const initFile = "/out/vault-init.json"

func newClient(token string) *vault.Client {
	cfg := vault.DefaultConfig() // VAULT_ADDR из окружения
	cfg.Timeout = 10 * time.Second
	c, err := vault.NewClient(cfg)
	must(err)
	c.SetToken(token)
	return c
}

// root — клиент с root-токеном: только для настройки стенда и опытов,
// где нужна административная сторона (роли, ключи).
func root() *vault.Client {
	b, err := os.ReadFile(initFile)
	must(err)
	var st struct {
		RootToken string `json:"root_token"`
	}
	must(json.Unmarshal(b, &st))
	return newClient(st.RootToken)
}

// cmdInit инициализирует Vault одним ключом (в проде — 5 частей и порог 3)
// и распечатывает его. Повторный запуск только распечатывает.
func cmdInit() map[string]any {
	c := newClient("")
	var st struct {
		RootToken string `json:"root_token"`
		Key       string `json:"key"`
	}
	inited, err := c.Sys().InitStatus()
	must(err)
	if !inited {
		r, err := c.Sys().Init(&vault.InitRequest{SecretShares: 1, SecretThreshold: 1})
		must(err)
		st.RootToken, st.Key = r.RootToken, r.KeysB64[0]
		b, _ := json.Marshal(st)
		must(os.WriteFile(initFile, b, 0o600))
	} else {
		b, err := os.ReadFile(initFile)
		must(err)
		must(json.Unmarshal(b, &st))
	}
	sealed, err := c.Sys().SealStatus()
	must(err)
	if sealed.Sealed {
		_, err = c.Sys().Unseal(st.Key)
		must(err)
	}
	h, err := c.Sys().Health()
	must(err)
	return map[string]any{"initialized": h.Initialized, "sealed": h.Sealed, "version": h.Version, "fresh": !inited}
}

func write(c *vault.Client, path string, data map[string]any) {
	_, err := c.Logical().Write(path, data)
	must(err)
}

func mount(c *vault.Client, path, typ string, opts map[string]string) {
	mounts, err := c.Sys().ListMounts()
	must(err)
	if _, ok := mounts[path+"/"]; ok {
		return
	}
	must(c.Sys().Mount(path, &vault.MountInput{Type: typ, Options: opts}))
}

func enableAuth(c *vault.Client, path string) {
	auths, err := c.Sys().ListAuth()
	must(err)
	if _, ok := auths[path+"/"]; ok {
		return
	}
	must(c.Sys().EnableAuthWithOptions(path, &vault.EnableAuthOptions{Type: path}))
}

// Политики: приложение читает только свои пути — минимальные права.
var policies = map[string]string{
	"app-kv":      `path "kv/data/app/*" { capabilities = ["read"] }`,
	"app-db":      `path "db/creds/app" { capabilities = ["read"] }`,
	"app-transit": `path "transit/encrypt/orders" { capabilities = ["update"] }` + "\n" + `path "transit/decrypt/orders" { capabilities = ["update"] }`,
	"agent-db":    `path "db/creds/agent" { capabilities = ["read"] }`,
}

const createRole = `CREATE ROLE "{{name}}" WITH LOGIN PASSWORD '{{password}}' VALID UNTIL '{{expiration}}'; GRANT SELECT ON orders TO "{{name}}";`

func cmdSetup() map[string]any {
	c := root()
	mount(c, "kv", "kv", map[string]string{"version": "2"})
	mount(c, "db", "database", nil)
	mount(c, "transit", "transit", nil)
	for _, a := range []string{"approle", "kubernetes", "jwt"} {
		enableAuth(c, a)
	}
	for name, p := range policies {
		must(c.Sys().PutPolicy(name, p))
	}
	write(c, "db/config/pg", map[string]any{
		"plugin_name":    "postgresql-database-plugin",
		"connection_url": "postgresql://{{username}}:{{password}}@pg:5432/app?sslmode=disable",
		"username":       "vaultadmin", "password": "vaultadmin-stand-only",
		"allowed_roles": "*",
	})
	// app — отзыв по умолчанию (REVOKE + DROP ROLE); app-terminate — сначала
	// разорвать сессии пользователя
	write(c, "db/roles/app", map[string]any{"db_name": "pg", "creation_statements": createRole,
		"default_ttl": "20s", "max_ttl": "40s"})
	write(c, "db/roles/app-terminate", map[string]any{"db_name": "pg", "creation_statements": createRole,
		"revocation_statements": `SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = '{{name}}'; REVOKE ALL ON orders FROM "{{name}}"; DROP ROLE IF EXISTS "{{name}}";`,
		"default_ttl":           "20s", "max_ttl": "40s"})
	// без суперпользователя: vault_mgr — полный цикл, vault_bare — только CREATEROLE
	for name, user := range map[string]string{"pg-restricted": "vault_mgr", "pg-nogrant": "vault_bare"} {
		write(c, "db/config/"+name, map[string]any{
			"plugin_name":    "postgresql-database-plugin",
			"connection_url": "postgresql://{{username}}:{{password}}@pg:5432/app?sslmode=disable",
			"username":       user, "password": map[string]string{"vault_mgr": "vault-mgr-stand-only", "vault_bare": "vault-bare-stand-only"}[user],
			"allowed_roles": "*", "verify_connection": true,
		})
	}
	write(c, "db/roles/app-restricted", map[string]any{"db_name": "pg-restricted", "creation_statements": createRole,
		"revocation_statements": `SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = '{{name}}'; REVOKE ALL ON orders FROM "{{name}}"; DROP ROLE IF EXISTS "{{name}}";`,
		"default_ttl":           "20s", "max_ttl": "40s"})
	write(c, "db/roles/app-nogrant", map[string]any{"db_name": "pg-nogrant", "creation_statements": createRole,
		"default_ttl": "20s", "max_ttl": "40s"})
	// аварийный отзыв: креды на 10 минут, отзыв досрочно — с разрывом сессий и без
	write(c, "db/roles/app-emergency", map[string]any{"db_name": "pg", "creation_statements": createRole,
		"revocation_statements": `SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = '{{name}}'; REVOKE ALL ON orders FROM "{{name}}"; DROP ROLE IF EXISTS "{{name}}";`,
		"default_ttl":           "10m", "max_ttl": "1h"})
	write(c, "db/roles/app-emergency-soft", map[string]any{"db_name": "pg", "creation_statements": createRole,
		"default_ttl": "10m", "max_ttl": "1h"})
	write(c, "db/roles/agent", map[string]any{"db_name": "pg", "creation_statements": createRole,
		"default_ttl": "20s", "max_ttl": "40s"})
	write(c, "transit/keys/orders", map[string]any{"type": "aes256-gcm96"})
	write(c, "auth/approle/role/once", map[string]any{"token_policies": "app-db,app-transit",
		"secret_id_num_uses": 1, "token_ttl": "10s", "token_max_ttl": "20s"})
	write(c, "auth/approle/role/short", map[string]any{"token_policies": "app-db", "secret_id_ttl": "10s"})
	write(c, "auth/approle/role/agent", map[string]any{"token_policies": "agent-db",
		"token_ttl": "60s", "token_max_ttl": "1h"})
	return map[string]any{"policies": len(policies)}
}
