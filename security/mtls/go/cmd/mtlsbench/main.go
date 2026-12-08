// mtlsbench — выпуск PKI, mTLS-сервер на Go и пробы для стенда security/mtls.
//
//	mtlsbench pki -dir /pki
//	mtlsbench server-cert -pki /pki -dir /work -ttl 20s
//	mtlsbench serve -cert … -key … -ca /pki/root.pem [-allow spiffe://…] [-crl … -crl-issuer …] [-reload keep|naive]
//	mtlsbench probe -pki /pki -url https://go-server:8443/ none foreign expired billing orders
//	mtlsbench load -pki /pki -dir /work -url … -dur 30s -swap-at 5s [-torn]
//	mtlsbench fetch -url … -ca ca.pem -cert c.pem -key c.key   (одна попытка с явными файлами)
//	mtlsbench certinfo -cert tls.crt                           (серийный номер, срок, URI SAN)
//	mtlsbench grpc-serve -cert … -key … -ca /pki/root.pem [-max-age 10s] [-grace 5s]
//	mtlsbench stream -pki /pki -url grpc-server:8443 -ttl 5s -dur 30s
//
// Каждая команда, кроме serve, печатает одну строку JSON.
package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"strings"
	"time"
)

func must(err error) {
	if err != nil {
		panic(err)
	}
}

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "команда: pki | server-cert | serve | probe | load")
		os.Exit(2)
	}
	fs := flag.NewFlagSet(os.Args[1], flag.ExitOnError)
	pki := fs.String("pki", "/pki", "каталог PKI")
	dir := fs.String("dir", "/pki", "каталог вывода")
	ttl := fs.Duration("ttl", 20*time.Second, "срок серверного сертификата")
	addr := fs.String("addr", ":8443", "адрес сервера")
	cert := fs.String("cert", "", "сертификат сервера (PEM, с цепочкой)")
	key := fs.String("key", "", "ключ сервера (PKCS#8)")
	caPath := fs.String("ca", "", "корень доверия для клиентских сертификатов")
	allow := fs.String("allow", "", "разрешённые SPIFFE ID через запятую")
	crlPath := fs.String("crl", "", "CRL для проверки отзыва")
	crlIssuer := fs.String("crl-issuer", "", "сертификат выпускающего CA (подпись CRL)")
	reload := fs.String("reload", "", "перечитывать сертификат: keep | naive")
	url := fs.String("url", "", "адрес сервера для проб")
	dur := fs.Duration("dur", 30*time.Second, "длительность нагрузки")
	swapAt := fs.Duration("swap-at", 5*time.Second, "момент замены сертификата")
	interval := fs.Duration("interval", 50*time.Millisecond, "пауза между запросами")
	torn := fs.Bool("torn", false, "неатомарная замена: сертификат, пауза, ключ")
	maxAge := fs.Duration("max-age", 0, "gRPC MaxConnectionAge; 0 — по умолчанию (бесконечно)")
	grace := fs.Duration("grace", 0, "gRPC MaxConnectionAgeGrace; 0 — по умолчанию (бесконечно)")
	must(fs.Parse(os.Args[2:]))

	var out map[string]any
	switch os.Args[1] {
	case "pki":
		out = cmdPKI(*dir)
	case "server-cert":
		out = cmdServerCert(*pki, *dir, *ttl)
	case "serve":
		var ids []string
		if *allow != "" {
			ids = strings.Split(*allow, ",")
		}
		cmdServe(serveOpts{addr: *addr, cert: *cert, key: *key, ca: *caPath, allow: ids,
			crl: *crlPath, crlIssuer: *crlIssuer, reload: *reload})
		return
	case "grpc-serve":
		cmdGRPCServe(*addr, *cert, *key, *caPath, *maxAge, *grace)
		return
	case "stream":
		out = cmdStream(*pki, *url, *ttl, *dur)
	case "probe":
		out = cmdProbe(*pki, *url, fs.Args())
	case "fetch":
		a := once(client(*caPath, *cert, *key), *url)
		out = map[string]any{"class": a.Class, "serial": a.Serial, "peer": a.Peer, "error": a.Error}
	case "certinfo":
		c := readCert(*cert)
		uris := []string{}
		for _, u := range c.URIs {
			uris = append(uris, u.String())
		}
		out = map[string]any{"serial": c.SerialNumber.String(), "not_before": c.NotBefore.UTC().Format(time.RFC3339),
			"not_after": c.NotAfter.UTC().Format(time.RFC3339), "uris": uris, "dns": c.DNSNames}
	case "load":
		out = cmdLoad(*pki, *dir, *url, *dur, *swapAt, *interval, *torn)
	default:
		fmt.Fprintln(os.Stderr, "неизвестная команда", os.Args[1])
		os.Exit(2)
	}
	b, err := json.Marshal(out)
	must(err)
	fmt.Println(string(b))
}
