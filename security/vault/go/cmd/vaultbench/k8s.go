package main

import (
	"bufio"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rsa"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"math/big"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const k8sNS = "cookbook-sec-vault"

// jwksToPEM — ключи подписи токенов ServiceAccount (JWKS кластера) в PEM для
// JWT auth: так Vault проверяет токен сам, не спрашивая кластер.
func jwksToPEM(path string) []string {
	b, err := os.ReadFile(path)
	must(err)
	var set struct {
		Keys []struct {
			Kty, N, E, Crv, X, Y string
		} `json:"keys"`
	}
	must(json.Unmarshal(b, &set))
	num := func(s string) *big.Int {
		raw, err := base64.RawURLEncoding.DecodeString(s)
		must(err)
		return new(big.Int).SetBytes(raw)
	}
	var out []string
	for _, k := range set.Keys {
		var pub any
		switch k.Kty {
		case "RSA":
			pub = &rsa.PublicKey{N: num(k.N), E: int(num(k.E).Int64())}
		case "EC":
			curve := map[string]elliptic.Curve{"P-256": elliptic.P256(), "P-384": elliptic.P384()}[k.Crv]
			pub = &ecdsa.PublicKey{Curve: curve, X: num(k.X), Y: num(k.Y)}
		default:
			continue
		}
		der, err := x509.MarshalPKIXPublicKey(pub)
		must(err)
		out = append(out, string(pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der})))
	}
	return out
}

func cmdK8sConfig(host, caFile, reviewerFile, jwksFile, issuer string) map[string]any {
	c := root()
	ca, err := os.ReadFile(caFile)
	must(err)
	reviewer, err := os.ReadFile(reviewerFile)
	must(err)
	write(c, "auth/kubernetes/config", map[string]any{
		"kubernetes_host": host, "kubernetes_ca_cert": string(ca),
		"token_reviewer_jwt": strings.TrimSpace(string(reviewer)), "disable_local_ca_jwt": true,
	})
	write(c, "auth/kubernetes/role/app", map[string]any{
		"bound_service_account_names": "app", "bound_service_account_namespaces": k8sNS,
		"audience": "vault", "token_policies": "app-kv", "token_ttl": "60s",
	})
	keys := jwksToPEM(jwksFile)
	write(c, "auth/jwt/config", map[string]any{"jwt_validation_pubkeys": keys, "bound_issuer": issuer})
	write(c, "auth/jwt/role/app", map[string]any{
		"role_type": "jwt", "bound_audiences": "vault", "user_claim": "sub",
		"bound_subject": "system:serviceaccount:" + k8sNS + ":app", "token_policies": "app-kv", "token_ttl": "60s",
	})
	return map[string]any{"jwks_keys": len(keys)}
}

func cmdK8sLogin(method, jwtFile string) map[string]any {
	jwt, err := os.ReadFile(jwtFile)
	must(err)
	s, err := newClient("").Logical().Write("auth/"+method+"/login",
		map[string]any{"role": "app", "jwt": strings.TrimSpace(string(jwt))})
	r := map[string]any{"accepted": err == nil, "error": errText(err)}
	if err == nil {
		r["policies"] = s.Auth.Policies
	}
	return r
}

func writeFile(path, s string) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	return os.WriteFile(path, []byte(s), 0o600)
}

// readEnv — PGUSER/PGPASSWORD из файла, который рисует Vault Agent.
func readEnv(path string) (string, string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", "", err
	}
	defer f.Close()
	m := map[string]string{}
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		if k, v, ok := strings.Cut(sc.Text(), "="); ok {
			m[k] = v
		}
	}
	return m["PGUSER"], m["PGPASSWORD"], nil
}

// cmdApp — «приложение» на кредах из файла агента: раз в секунду новое
// соединение и запрос. once — файл прочитан при старте; reread — перед
// каждым подключением.
func cmdApp(path, mode string, dur time.Duration) map[string]any {
	var user, pass string
	deadline := time.Now().Add(60 * time.Second)
	for user == "" { // агент мог ещё не нарисовать файл
		if time.Now().After(deadline) {
			panic("агент не нарисовал " + path + " за 60 с")
		}
		user, pass, _ = readEnv(path)
		time.Sleep(200 * time.Millisecond)
	}
	users := map[string]bool{}
	attempts, errs, firstErr := 0, 0, -1
	start := time.Now()
	for time.Since(start) < dur {
		if mode == "reread" {
			if u, p, err := readEnv(path); err == nil && u != "" {
				user, pass = u, p
			}
		}
		users[user] = true
		attempts++
		conn, err := pgConnect(user, pass)
		if err == nil {
			err = pgQuery(conn)
			conn.Close(ctx)
		}
		if err != nil {
			errs++
			if firstErr < 0 {
				firstErr = int(time.Since(start).Seconds())
			}
		}
		time.Sleep(time.Second)
	}
	return map[string]any{"mode": mode, "attempts": attempts, "errors": errs, "first_error_s": firstErr,
		"users_seen": len(users)}
}
