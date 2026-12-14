package main

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"sync"
	"time"

	vault "github.com/hashicorp/vault/api"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

var ctx = context.Background()

func errText(err error) string {
	if err == nil {
		return ""
	}
	s := err.Error()
	if len(s) > 200 {
		s = s[:200]
	}
	return s
}

// --- KV v2 ----------------------------------------------------------------

func cmdKV() map[string]any {
	c := root()
	kv := c.KVv2("kv")
	const p = "exp/db"
	_ = kv.DeleteMetadata(ctx, p)
	write(c, "kv/metadata/"+p, map[string]any{"max_versions": 3})
	for _, v := range []string{"v1", "v2", "v3"} {
		_, err := kv.Put(ctx, p, map[string]any{"password": v})
		must(err)
	}
	first, err := kv.GetVersion(ctx, p, 1)
	must(err)
	_, casErr := kv.Put(ctx, p, map[string]any{"password": "lost-update"}, vault.WithCheckAndSet(2))

	must(kv.Delete(ctx, p)) // мягко: последняя версия
	del, err := kv.Get(ctx, p)
	afterDelete := err != nil || del == nil || del.Data == nil
	must(kv.Undelete(ctx, p, []int{3}))
	back, err := kv.Get(ctx, p)
	must(err)

	must(kv.Destroy(ctx, p, []int{2}))
	_ = kv.Undelete(ctx, p, []int{2})
	des, err := kv.GetVersion(ctx, p, 2)
	afterDestroy := err != nil || des == nil || des.Data == nil

	_, err = kv.Put(ctx, p, map[string]any{"password": "v4"})
	must(err)
	old, err := kv.GetVersion(ctx, p, 1)
	oldest := err != nil || old == nil || old.Data == nil
	meta, err := kv.GetMetadata(ctx, p)
	must(err)
	kept := []int{}
	for i := 1; i <= meta.CurrentVersion; i++ {
		if _, ok := meta.Versions[fmt.Sprint(i)]; ok {
			kept = append(kept, i)
		}
	}
	return map[string]any{
		"version1_read":        first.Data["password"] == "v1",
		"cas_rejected":         casErr != nil,
		"cas_error":            errText(casErr),
		"deleted_read_empty":   afterDelete,
		"undelete_restores":    back.Data["password"] == "v3",
		"destroyed_unreadable": afterDestroy,
		"oldest_pruned":        oldest,
		"versions_kept":        kept,
		"current_version":      meta.CurrentVersion,
		"max_versions":         meta.MaxVersions,
	}
}

// --- dynamic secrets ------------------------------------------------------

func pgConnect(user, pass string) (*pgx.Conn, error) {
	cctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	return pgx.Connect(cctx, fmt.Sprintf("postgres://%s:%s@pg:5432/app?sslmode=disable", user, pass))
}

func pgQuery(conn *pgx.Conn) error {
	qctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	var n int
	return conn.QueryRow(qctx, "SELECT count(*) FROM orders").Scan(&n)
}

// pgClass — класс ошибки запроса для сводки: что случилось с соединением или правами.
func pgClass(err error) string {
	s := err.Error()
	switch {
	case strings.Contains(s, "terminating connection"), strings.Contains(s, "conn closed"),
		strings.Contains(s, "unexpected EOF"), strings.Contains(s, "connection reset"):
		return "соединение разорвано"
	case strings.Contains(s, "permission denied"):
		return "permission denied"
	case strings.Contains(s, "password authentication failed"), strings.Contains(s, "does not exist"),
		strings.Contains(s, "SQLSTATE 28"):
		return "вход отклонён"
	}
	return "другое"
}

// cmdEmergency — аварийный отзыв lease задолго до VALID UNTIL при работающем пуле.
func cmdEmergency(terminate bool) map[string]any {
	c := root()
	role := "app-emergency-soft"
	if terminate {
		role = "app-emergency"
	}
	s, err := c.Logical().Read("db/creds/" + role)
	must(err)
	user, pass := s.Data["username"].(string), s.Data["password"].(string)
	cfg, err := pgxpool.ParseConfig(fmt.Sprintf("postgres://%s:%s@pg:5432/app?sslmode=disable", user, pass))
	must(err)
	cfg.MaxConns, cfg.MinConns = 4, 4
	pool, err := pgxpool.NewWithConfig(ctx, cfg)
	must(err)
	defer pool.Close()

	type event struct {
		at  time.Duration
		err error
	}
	var mu sync.Mutex
	var events []event
	start := time.Now()
	stop := make(chan struct{})
	var wg sync.WaitGroup
	for w := 0; w < 4; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for {
				select {
				case <-stop:
					return
				default:
				}
				qctx, cancel := context.WithTimeout(ctx, 2*time.Second)
				var n int
				err := pool.QueryRow(qctx, "SELECT count(*) FROM orders").Scan(&n)
				cancel()
				mu.Lock()
				events = append(events, event{time.Since(start), err})
				mu.Unlock()
				time.Sleep(100 * time.Millisecond)
			}
		}()
	}
	time.Sleep(3 * time.Second)
	admin, err := pgConnect("vaultadmin", "vaultadmin-stand-only")
	must(err)
	var validUntil time.Time
	must(admin.QueryRow(ctx, "SELECT rolvaliduntil FROM pg_roles WHERE rolname = $1", user).Scan(&validUntil))
	left := time.Until(validUntil).Seconds()
	revStart := time.Since(start)
	// Sync: true — как vault lease revoke -sync: вызов возвращается после отзыва,
	// а не после постановки в очередь. «После отзыва» ниже — после этого возврата.
	must(c.Sys().RevokeWithOptions(&vault.RevokeOptions{LeaseID: s.LeaseID, Sync: true}))
	revDone := time.Since(start)
	time.Sleep(4 * time.Second)
	close(stop)
	wg.Wait()

	beforeOK, beforeErr, afterOK, afterErr := 0, 0, 0, 0
	classes := map[string]bool{}
	for _, e := range events {
		switch {
		case e.at < revStart && e.err == nil:
			beforeOK++
		case e.at < revStart:
			beforeErr++
		case e.at > revDone && e.err == nil:
			afterOK++
		case e.at > revDone:
			afterErr++
			classes[pgClass(e.err)] = true
		}
	}
	cls := []string{}
	for k := range classes {
		cls = append(cls, k)
	}
	sort.Strings(cls)
	newConn, newErr := pgConnect(user, pass)
	if newConn != nil {
		newConn.Close(ctx)
	}
	var roleLeft bool
	must(admin.QueryRow(ctx, "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = $1)", user).Scan(&roleLeft))
	admin.Close(ctx)
	newClass := ""
	if newErr != nil {
		newClass = pgClass(newErr)
	}
	return map[string]any{
		"role":                            role,
		"before_ok":                       beforeOK > 0,
		"before_errors":                   beforeErr,
		"after_ok":                        afterOK,
		"after_errors_present":            afterErr > 0,
		"after_error_classes":             cls,
		"new_connect_rejected":            newErr != nil,
		"new_connect_class":               newClass,
		"role_dropped":                    !roleLeft,
		"valid_until_left_s":              left,
		"revoked_long_before_valid_until": left > 540,
		"revoke_ms":                       (revDone - revStart).Milliseconds(),
		"revoke_sync":                     true,
	}
}

// cmdNoGrant — отрицательный контроль: роль Vault только с CREATEROLE не может выдать право на таблицу.
func cmdNoGrant() map[string]any {
	c := root()
	_, err := c.Logical().Read("db/creds/app-nogrant")
	admin, aerr := pgConnect("vaultadmin", "vaultadmin-stand-only")
	must(aerr)
	var left int
	must(admin.QueryRow(ctx, "SELECT count(*) FROM pg_roles WHERE rolname LIKE '%app-nogr%'").Scan(&left))
	admin.Close(ctx)
	return map[string]any{
		"role":                        "app-nogrant",
		"creds_rejected":              err != nil,
		"permission_denied_on_orders": err != nil && strings.Contains(err.Error(), "permission denied for table orders"),
		"error":                       errText(err),
		"roles_left":                  left,
	}
}

func cmdDynamic(terminate bool, role string) map[string]any {
	c := root()
	if role == "" {
		role = "app"
		if terminate {
			role = "app-terminate"
		}
	}
	s1, err := c.Logical().Read("db/creds/" + role)
	must(err)
	s2, err := c.Logical().Read("db/creds/" + role)
	must(err)
	user, pass := s1.Data["username"].(string), s1.Data["password"].(string)
	start := time.Now()
	conn, err := pgConnect(user, pass)
	must(err)
	firstQuery := pgQuery(conn)

	// продление: на 10-й секунде на 20 с (до 30-й), на 25-й — снова; второе
	// упирается в max_ttl (40 с от выдачи)
	time.Sleep(10*time.Second - time.Since(start))
	r1, err := c.Sys().Renew(s1.LeaseID, 20)
	must(err)
	time.Sleep(25*time.Second - time.Since(start))
	r2, err := c.Sys().Renew(s1.LeaseID, 20)
	must(err)
	// ждём истечения max_ttl и отзыва
	time.Sleep(44*time.Second - time.Since(start))

	newConn, newErr := pgConnect(user, pass)
	if newConn != nil {
		newConn.Close(ctx)
	}
	pingErr := func() error {
		pctx, cancel := context.WithTimeout(ctx, 5*time.Second)
		defer cancel()
		_, err := conn.Exec(pctx, "SELECT 1")
		return err
	}()
	queryErr := pgQuery(conn)
	conn.Close(ctx)

	admin, err := pgConnect("vaultadmin", "vaultadmin-stand-only")
	must(err)
	var roleLeft bool
	must(admin.QueryRow(ctx, "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = $1)", user).Scan(&roleLeft))
	admin.Close(ctx)
	_, _ = c.Logical().Write("sys/leases/revoke-prefix/db/creds/"+role, nil)

	return map[string]any{
		"role":               role,
		"distinct_users":     user != s2.Data["username"].(string),
		"lease_ttl":          s1.LeaseDuration,
		"first_query_ok":     firstQuery == nil,
		"renew1_ttl":         r1.LeaseDuration,
		"renew2_ttl":         r2.LeaseDuration,
		"renew_capped":       r2.LeaseDuration < 20,
		"new_login_rejected": newErr != nil,
		"new_login_error":    errText(newErr),
		"open_conn_alive":    pingErr == nil,
		"open_conn_error":    errText(pingErr),
		"open_query_ok":      queryErr == nil,
		"open_query_error":   errText(queryErr),
		"role_dropped":       !roleLeft,
	}
}

// --- transit --------------------------------------------------------------

func b64(s string) string { return base64.StdEncoding.EncodeToString([]byte(s)) }

func cmdTransit() map[string]any {
	c := root()
	// ключ с нуля: версия 1, без минимальной версии расшифровки
	_, _ = c.Logical().Write("transit/keys/exp/config", map[string]any{"deletion_allowed": true})
	_, _ = c.Logical().Delete("transit/keys/exp")
	write(c, "transit/keys/exp", map[string]any{"type": "aes256-gcm96"})
	enc := func() string {
		s, err := c.Logical().Write("transit/encrypt/exp", map[string]any{"plaintext": b64("card 4111")})
		must(err)
		return s.Data["ciphertext"].(string)
	}
	dec := func(ct string) (string, error) {
		s, err := c.Logical().Write("transit/decrypt/exp", map[string]any{"ciphertext": ct})
		if err != nil {
			return "", err
		}
		b, _ := base64.StdEncoding.DecodeString(s.Data["plaintext"].(string))
		return string(b), nil
	}
	v1 := enc()
	write(c, "transit/keys/exp/rotate", nil)
	v2 := enc()
	oldPlain, oldErr := dec(v1)
	rw, err := c.Logical().Write("transit/rewrap/exp", map[string]any{"ciphertext": v1})
	must(err)
	rewrapped := rw.Data["ciphertext"].(string)
	write(c, "transit/keys/exp/config", map[string]any{"min_decryption_version": 2})
	_, minErr := dec(v1)
	rwPlain, rwErr := dec(rewrapped)
	_, exportErr := c.Logical().Read("transit/export/encryption-key/exp")
	prefix := func(ct string) string { return strings.Join(strings.SplitN(ct, ":", 3)[:2], ":") }
	return map[string]any{
		"v1_prefix":           prefix(v1),
		"v2_prefix":           prefix(v2),
		"old_decrypts":        oldErr == nil && oldPlain == "card 4111",
		"rewrap_prefix":       prefix(rewrapped),
		"rewrap_decrypts":     rwErr == nil && rwPlain == "card 4111",
		"min_version_rejects": minErr != nil,
		"min_version_error":   errText(minErr),
		"export_rejected":     exportErr != nil,
		"export_error":        errText(exportErr),
	}
}

// --- AppRole --------------------------------------------------------------

func login(c *vault.Client, data map[string]any) (*vault.Secret, error) {
	return c.Logical().Write("auth/approle/login", data)
}

func secretID(c *vault.Client, role string) (string, string) {
	r, err := c.Logical().Read("auth/approle/role/" + role + "/role-id")
	must(err)
	s, err := c.Logical().Write("auth/approle/role/"+role+"/secret-id", nil)
	must(err)
	return r.Data["role_id"].(string), s.Data["secret_id"].(string)
}

func cmdAppRole() map[string]any {
	c := root()
	anon := newClient("")
	rid, sid := secretID(c, "once")
	first, err1 := login(anon, map[string]any{"role_id": rid, "secret_id": sid})
	_, err2 := login(anon, map[string]any{"role_id": rid, "secret_id": sid})
	_, errNoSecret := login(anon, map[string]any{"role_id": rid})

	// токен: token_ttl 10 с, token_max_ttl 20 с — продление на час упирается в максимум
	tok := newClient(first.Auth.ClientToken)
	r, err := tok.Auth().Token().RenewSelf(3600)
	must(err)

	// secret_id_ttl 10 с: вход раз в секунду с 8-й по 90-ю секунду — когда
	// истёкший secret_id перестаёт пускать
	srid, ssid := secretID(c, "short")
	created := time.Now()
	lastOK, firstReject := -1.0, -1.0
	var errExpired error
	for t := 8 * time.Second; t <= 90*time.Second; t += time.Second {
		time.Sleep(t - time.Since(created))
		_, err := login(anon, map[string]any{"role_id": srid, "secret_id": ssid})
		at := time.Since(created).Seconds()
		if err != nil {
			firstReject, errExpired = at, err
			break
		}
		lastOK = at
	}

	return map[string]any{
		"first_login_ok":          err1 == nil,
		"second_login_rejected":   err2 != nil,
		"second_login_error":      errText(err2),
		"role_id_only_rejected":   errNoSecret != nil,
		"token_ttl":               first.Auth.LeaseDuration,
		"renewed_ttl":             r.Auth.LeaseDuration,
		"renew_capped":            r.Auth.LeaseDuration <= 20,
		"expired_secret_rejected": errExpired != nil,
		"secret_last_ok_s":        lastOK,
		"secret_first_reject_s":   firstReject,
		"expired_secret_error":    errText(errExpired),
		"policies":                first.Auth.Policies,
	}
}

func cmdAgentCreds() map[string]any {
	c := root()
	rid, sid := secretID(c, "agent")
	must(writeFile("/out/agent/role_id", rid))
	must(writeFile("/out/agent/secret_id", sid))
	return map[string]any{"ok": true}
}

func pretty(v any) string {
	b, _ := json.Marshal(v)
	return string(b)
}
