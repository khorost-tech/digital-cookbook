package main

import (
	"crypto/tls"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// client — HTTPS-клиент с корнем стенда и (если задан) клиентским
// сертификатом. Соединения не переиспользуются: каждая попытка — новое
// рукопожатие.
func client(ca, cert, key string) *http.Client {
	cfg := &tls.Config{RootCAs: readPool(ca), MinVersion: tls.VersionTLS13}
	if cert != "" {
		c, err := tls.LoadX509KeyPair(cert, key)
		must(err)
		cfg.Certificates = []tls.Certificate{c}
	}
	return &http.Client{Timeout: 5 * time.Second,
		Transport: &http.Transport{TLSClientConfig: cfg, DisableKeepAlives: true}}
}

// classify сводит ошибку к классу: тексты Go и Java различаются, а
// сравнивать надо причину отказа.
func classify(err error, status int) string {
	if err == nil {
		switch status {
		case 200:
			return "accepted"
		case 403:
			return "http-403"
		default:
			return "http-other"
		}
	}
	s := err.Error()
	for _, c := range []struct{ sub, class string }{
		{"certificate required", "alert-certificate-required"},
		{"unknown certificate authority", "alert-unknown-ca"},
		{"expired certificate", "alert-certificate-expired"},
		{"certificate has expired", "server-cert-expired"},
		{"revoked certificate", "alert-certificate-revoked"},
		{"bad certificate", "alert-bad-certificate"},
		{"unknown certificate", "alert-certificate-unknown"}, // certificate_unknown; после «authority»
		{"handshake failure", "alert-handshake-failure"},
		{"internal error", "alert-internal-error"},
		{"connection reset", "connection-reset"},
		{"EOF", "eof"},
		{"connection refused", "connection-refused"},
	} {
		if strings.Contains(s, c.sub) {
			return c.class
		}
	}
	return "other"
}

type attempt struct {
	Class  string `json:"class"`
	Status int    `json:"status,omitempty"`
	Peer   string `json:"peer,omitempty"`
	Error  string `json:"error,omitempty"`
	Serial string `json:"serial,omitempty"` // серийный номер сертификата сервера
}

func once(c *http.Client, url string) attempt {
	resp, err := c.Get(url)
	if err != nil {
		return attempt{Class: classify(err, 0), Error: err.Error()}
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	a := attempt{Class: classify(nil, resp.StatusCode), Status: resp.StatusCode}
	if resp.TLS != nil && len(resp.TLS.PeerCertificates) > 0 {
		a.Serial = resp.TLS.PeerCertificates[0].SerialNumber.String()
	}
	var m map[string]string
	if json.Unmarshal(body, &m) == nil {
		a.Peer = m["peer"]
	}
	return a
}

// cmdProbe — одна попытка каждым клиентом из списка к url; клиент "none" —
// без сертификата.
func cmdProbe(pkiDir, url string, clients []string) map[string]any {
	res := map[string]any{}
	for _, name := range clients {
		cert, key := "", ""
		if name != "none" {
			cert, key = filepath.Join(pkiDir, name+".pem"), filepath.Join(pkiDir, name+".key")
		}
		res[name] = once(client(filepath.Join(pkiDir, "root.pem"), cert, key), url)
	}
	return res
}

// cmdLoad — нагрузка на время замены серверного сертификата. Каждые interval
// новое рукопожатие; на swapAt файлы сертификата в dir заменяются новыми
// (заранее выпущенными в dir/next.*): атомарно — переименованием, или
// «рвано» — сертификат, пауза, ключ.
func cmdLoad(pkiDir, dir, url string, dur, swapAt, interval time.Duration, torn bool) map[string]any {
	c := client(filepath.Join(pkiDir, "root.pem"), filepath.Join(pkiDir, "orders.pem"), filepath.Join(pkiDir, "orders.key"))
	start := time.Now()
	swapped := false
	var first, last string
	errs, total, firstNewMs, errFirstMs, errLastMs := 0, 0, -1, -1, -1
	classes := map[string]int{}
	for time.Since(start) < dur {
		t := time.Since(start)
		if !swapped && t >= swapAt {
			// замена идёт параллельно с запросами: «рваная» держит паузу
			// между сертификатом и ключом, и запросы в неё попадают
			go swap(dir, torn)
			swapped = true
		}
		a := once(c, url)
		total++
		ms := int(time.Since(start).Milliseconds())
		if a.Class != "accepted" {
			errs++
			classes[a.Class]++
			if errFirstMs < 0 {
				errFirstMs = ms
			}
			errLastMs = ms
		} else {
			if first == "" {
				first = a.Serial
			}
			if a.Serial != first && firstNewMs < 0 {
				firstNewMs = ms
			}
			last = a.Serial
		}
		time.Sleep(interval)
	}
	return map[string]any{"requests": total, "errors": errs, "error_classes": classes,
		"switched": last != "" && last != first, "first_new_ms": firstNewMs,
		"first_error_ms": errFirstMs, "last_error_ms": errLastMs}
}

func swap(dir string, torn bool) {
	cert, key := filepath.Join(dir, "server.pem"), filepath.Join(dir, "server.key")
	ncert, nkey := filepath.Join(dir, "next", "server.pem"), filepath.Join(dir, "next", "server.key")
	if !torn {
		// сначала копии рядом, потом переименование: каждый файл меняется
		// разом, а пара — с промежутком в микросекунды
		copyFile(ncert, cert+".tmp")
		copyFile(nkey, key+".tmp")
		must(os.Rename(cert+".tmp", cert))
		must(os.Rename(key+".tmp", key))
		return
	}
	copyFile(ncert, cert)
	time.Sleep(500 * time.Millisecond)
	copyFile(nkey, key)
}

func copyFile(from, to string) {
	b, err := os.ReadFile(from)
	must(err)
	must(os.WriteFile(to, b, 0o644))
}
