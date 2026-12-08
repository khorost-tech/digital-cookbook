package main

import (
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"log"
	"net/http"
	"os"
	"slices"
	"strings"
	"sync"
	"time"
)

type serveOpts struct {
	addr, cert, key, ca string
	allow               []string // разрешённые SPIFFE ID; пусто — только цепочка
	crl, crlIssuer      string   // проверка отзыва по CRL; пусто — без неё
	reload              string   // "" — один раз при старте, "naive", "keep"
}

func readPool(path string) *x509.CertPool {
	b, err := os.ReadFile(path)
	must(err)
	p := x509.NewCertPool()
	if !p.AppendCertsFromPEM(b) {
		panic("нет сертификатов в " + path)
	}
	return p
}

func readCert(path string) *x509.Certificate {
	b, err := os.ReadFile(path)
	must(err)
	blk, _ := pem.Decode(b)
	c, err := x509.ParseCertificate(blk.Bytes)
	must(err)
	return c
}

// checkCRL — то, чего crypto/tls не делает сам: отзыв листа по CRL
// выпускающего CA. Список должен быть подписан этим CA и не просрочен; иначе
// отказ (строгий режим — состояние отзыва неизвестно).
func checkCRL(crlPath string, issuer *x509.Certificate, leaf *x509.Certificate) error {
	b, err := os.ReadFile(crlPath)
	if err != nil {
		return err
	}
	blk, _ := pem.Decode(b)
	rl, err := x509.ParseRevocationList(blk.Bytes)
	if err != nil {
		return err
	}
	if err := rl.CheckSignatureFrom(issuer); err != nil {
		return fmt.Errorf("подпись CRL: %w", err)
	}
	if time.Now().After(rl.NextUpdate) {
		return errors.New("CRL просрочен: состояние отзыва неизвестно")
	}
	for _, e := range rl.RevokedCertificateEntries {
		if e.SerialNumber.Cmp(leaf.SerialNumber) == 0 {
			return errors.New("сертификат отозван")
		}
	}
	return nil
}

// reloader отдаёт текущую пару сертификат + ключ и перечитывает файлы, когда
// меняется время модификации любого из них. keep — при ошибке загрузки
// (ключ не от сертификата посреди замены) оставить прежнюю пару; без keep —
// вернуть ошибку, и рукопожатие сорвётся.
type reloader struct {
	cert, key string
	keep      bool
	mu        sync.Mutex
	stamp     string
	cur       *tls.Certificate
}

func (r *reloader) get(*tls.ClientHelloInfo) (*tls.Certificate, error) {
	r.mu.Lock()
	defer r.mu.Unlock()
	st := stamp(r.cert) + "|" + stamp(r.key)
	if st == r.stamp && r.cur != nil {
		return r.cur, nil
	}
	c, err := tls.LoadX509KeyPair(r.cert, r.key)
	if err != nil {
		if r.keep && r.cur != nil {
			return r.cur, nil
		}
		return nil, err
	}
	r.cur, r.stamp = &c, st
	return r.cur, nil
}

func stamp(path string) string {
	fi, err := os.Stat(path)
	if err != nil {
		return "missing"
	}
	return fmt.Sprintf("%d-%d", fi.ModTime().UnixNano(), fi.Size())
}

func spiffeID(c *x509.Certificate) string {
	for _, u := range c.URIs {
		if u.Scheme == "spiffe" {
			return u.String()
		}
	}
	return ""
}

func cmdServe(o serveOpts) {
	cfg := &tls.Config{
		ClientAuth: tls.RequireAndVerifyClientCert,
		ClientCAs:  readPool(o.ca),
		MinVersion: tls.VersionTLS13,
	}
	switch o.reload {
	case "":
		c, err := tls.LoadX509KeyPair(o.cert, o.key)
		must(err)
		cfg.Certificates = []tls.Certificate{c}
	case "naive", "keep":
		r := &reloader{cert: o.cert, key: o.key, keep: o.reload == "keep"}
		cfg.GetCertificate = r.get
	default:
		panic("reload: " + o.reload)
	}
	var issuer *x509.Certificate
	if o.crl != "" {
		issuer = readCert(o.crlIssuer)
	}
	// VerifyConnection вызывается после проверки цепочки: здесь — то, что
	// цепочка не говорит (кто именно пришёл и не отозван ли он).
	cfg.VerifyConnection = func(cs tls.ConnectionState) error {
		leaf := cs.PeerCertificates[0]
		if o.crl != "" {
			if err := checkCRL(o.crl, issuer, leaf); err != nil {
				return err
			}
		}
		if len(o.allow) > 0 && !slices.Contains(o.allow, spiffeID(leaf)) {
			return fmt.Errorf("identity %q не в списке разрешённых", spiffeID(leaf))
		}
		return nil
	}
	h := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		peer := r.TLS.PeerCertificates[0]
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]string{"server": "go", "peer": spiffeID(peer)})
	})
	srv := &http.Server{Addr: o.addr, Handler: h, TLSConfig: cfg, ReadHeaderTimeout: 5 * time.Second,
		ErrorLog: log.New(os.Stderr, "", 0)}
	log.Printf("go-server %s: allow=%s crl=%q reload=%q", o.addr, strings.Join(o.allow, ","), o.crl, o.reload)
	must(srv.ListenAndServeTLS("", ""))
}
