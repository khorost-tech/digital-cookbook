package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"math/big"
	"net/url"
	"os"
	"path/filepath"
	"time"
)

// Удостоверяющий центр стенда: сертификат и ключ, которым он подписывает.
type ca struct {
	cert *x509.Certificate
	key  *ecdsa.PrivateKey
}

const trustDomain = "spiffe://cookbook.test/ns/shop/sa/"

func newKey() *ecdsa.PrivateKey {
	k, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	must(err)
	return k
}

func serial() *big.Int {
	n, err := rand.Int(rand.Reader, new(big.Int).Lsh(big.NewInt(1), 62))
	must(err)
	return n
}

// issue подписывает шаблон удостоверяющим центром parent; parent == nil —
// самоподписанный корень.
func issue(tpl *x509.Certificate, key *ecdsa.PrivateKey, parent *ca) *ca {
	tpl.SerialNumber = serial()
	signer, signerKey := tpl, key
	if parent != nil {
		signer, signerKey = parent.cert, parent.key
	}
	der, err := x509.CreateCertificate(rand.Reader, tpl, signer, &key.PublicKey, signerKey)
	must(err)
	c, err := x509.ParseCertificate(der)
	must(err)
	return &ca{c, key}
}

func caTemplate(cn string, maxPath int) *x509.Certificate {
	return &x509.Certificate{
		Subject:               pkix.Name{CommonName: cn},
		NotBefore:             time.Now().Add(-time.Hour),
		NotAfter:              time.Now().Add(24 * time.Hour),
		IsCA:                  true,
		BasicConstraintsValid: true,
		MaxPathLen:            maxPath,
		MaxPathLenZero:        maxPath == 0,
		KeyUsage:              x509.KeyUsageCertSign | x509.KeyUsageCRLSign,
	}
}

// leaf — листовой сертификат: сервису с SPIFFE ID (клиент) или с DNS-именами
// (сервер).
func leaf(svc string, dns []string, from, to time.Time) *x509.Certificate {
	t := &x509.Certificate{
		Subject:     pkix.Name{CommonName: svc},
		NotBefore:   from,
		NotAfter:    to,
		KeyUsage:    x509.KeyUsageDigitalSignature,
		ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageClientAuth, x509.ExtKeyUsageServerAuth},
		DNSNames:    dns,
	}
	if svc != "" {
		u, err := url.Parse(trustDomain + svc)
		must(err)
		t.URIs = []*url.URL{u}
	}
	return t
}

func writePEM(path, typ string, der []byte) {
	must(os.WriteFile(path, pem.EncodeToMemory(&pem.Block{Type: typ, Bytes: der}), 0o644))
}

func appendPEM(path, typ string, der []byte) {
	f, err := os.OpenFile(path, os.O_APPEND|os.O_WRONLY, 0o644)
	must(err)
	_, err = f.Write(pem.EncodeToMemory(&pem.Block{Type: typ, Bytes: der}))
	must(err)
	must(f.Close())
}

// save пишет <name>.pem (лист и, если есть, промежуточный) и <name>.key (PKCS#8).
func save(dir, name string, c *ca, chain *ca) {
	writePEM(filepath.Join(dir, name+".pem"), "CERTIFICATE", c.cert.Raw)
	if chain != nil {
		appendPEM(filepath.Join(dir, name+".pem"), "CERTIFICATE", chain.cert.Raw)
	}
	der, err := x509.MarshalPKCS8PrivateKey(c.key)
	must(err)
	writePEM(filepath.Join(dir, name+".key"), "PRIVATE KEY", der)
}

func loadCA(dir, name string) *ca {
	b, err := os.ReadFile(filepath.Join(dir, name+".pem"))
	must(err)
	blk, _ := pem.Decode(b)
	c, err := x509.ParseCertificate(blk.Bytes)
	must(err)
	kb, err := os.ReadFile(filepath.Join(dir, name+".key"))
	must(err)
	kblk, _ := pem.Decode(kb)
	k, err := x509.ParsePKCS8PrivateKey(kblk.Bytes)
	must(err)
	return &ca{c, k.(*ecdsa.PrivateKey)}
}

// crl — список отзыва выпускающего CA на интервал [this, next].
func crl(dir, name string, issuer *ca, revoked []*big.Int, this, next time.Time) {
	var entries []x509.RevocationListEntry
	for _, s := range revoked {
		entries = append(entries, x509.RevocationListEntry{SerialNumber: s, RevocationTime: this})
	}
	der, err := x509.CreateRevocationList(rand.Reader, &x509.RevocationList{
		Number: serial(), ThisUpdate: this, NextUpdate: next, RevokedCertificateEntries: entries,
	}, issuer.cert, issuer.key)
	must(err)
	writePEM(filepath.Join(dir, name+".pem"), "X509 CRL", der)
}

// cmdPKI выпускает всё для осей identity и revocation. Ключи новые на каждый
// прогон; исходы от них не зависят.
func cmdPKI(dir string) map[string]any {
	must(os.MkdirAll(dir, 0o755))
	now := time.Now()
	root := issue(caTemplate("cookbook mtls root", 1), newKey(), nil)
	inter := issue(caTemplate("cookbook mtls issuing", 0), newKey(), root)
	foreignRoot := issue(caTemplate("foreign root", 1), newKey(), nil)
	save(dir, "root", root, nil)
	save(dir, "issuing", inter, nil)

	server := issue(leaf("", []string{"go-server", "java-server", "grpc-server", "localhost"}, now.Add(-time.Hour), now.Add(24*time.Hour)), newKey(), inter)
	save(dir, "server", server, inter)
	for _, svc := range []string{"orders", "billing"} {
		save(dir, svc, issue(leaf(svc, nil, now.Add(-time.Hour), now.Add(24*time.Hour)), newKey(), inter), inter)
	}
	save(dir, "foreign", issue(leaf("orders", nil, now.Add(-time.Hour), now.Add(24*time.Hour)), newKey(), foreignRoot), nil)
	save(dir, "expired", issue(leaf("orders", nil, now.Add(-48*time.Hour), now.Add(-24*time.Hour)), newKey(), inter), inter)
	revoked := issue(leaf("orders", nil, now.Add(-time.Hour), now.Add(24*time.Hour)), newKey(), inter)
	save(dir, "revoked", revoked, inter)
	crl(dir, "crl", inter, []*big.Int{revoked.cert.SerialNumber}, now.Add(-time.Minute), now.Add(time.Hour))
	crl(dir, "crl-stale", inter, []*big.Int{revoked.cert.SerialNumber}, now.Add(-2*time.Hour), now.Add(-time.Hour))
	return map[string]any{"dir": dir, "revoked_serial": revoked.cert.SerialNumber.String()}
}

// cmdServerCert выпускает серверный сертификат на ttl в dir/server.{pem,key}.
func cmdServerCert(pkiDir, dir string, ttl time.Duration) map[string]any {
	inter := loadCA(pkiDir, "issuing")
	now := time.Now()
	c := issue(leaf("", []string{"go-server", "java-server", "localhost"}, now.Add(-time.Minute), now.Add(ttl)), newKey(), inter)
	must(os.MkdirAll(dir, 0o755))
	save(dir, "server", c, inter)
	return map[string]any{"serial": c.cert.SerialNumber.String(), "not_after": c.cert.NotAfter.UTC().Format(time.RFC3339)}
}
