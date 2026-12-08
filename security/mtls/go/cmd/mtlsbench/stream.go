//go:build !nogrpc

package main

// Долгий gRPC-stream поверх mTLS: что происходит с открытым соединением,
// когда истекает сертификат клиента, и что делают MaxConnectionAge и
// MaxConnectionAgeGrace. Сервис — стандартный health из grpc-go: Watch —
// серверный stream, Check — unary; proto стенду не нужен.

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"io"
	"log"
	"net"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials"
	healthpb "google.golang.org/grpc/health/grpc_health_v1"
	"google.golang.org/grpc/keepalive"
	"google.golang.org/grpc/status"
)

// tickHealth — health, у которого Watch шлёт SERVING каждые 0,5 с, пока жив stream.
type tickHealth struct {
	healthpb.UnimplementedHealthServer
}

func (tickHealth) Check(context.Context, *healthpb.HealthCheckRequest) (*healthpb.HealthCheckResponse, error) {
	return &healthpb.HealthCheckResponse{Status: healthpb.HealthCheckResponse_SERVING}, nil
}

func (tickHealth) Watch(_ *healthpb.HealthCheckRequest, s healthpb.Health_WatchServer) error {
	t := time.NewTicker(500 * time.Millisecond)
	defer t.Stop()
	for {
		if err := s.Send(&healthpb.HealthCheckResponse{Status: healthpb.HealthCheckResponse_SERVING}); err != nil {
			return err
		}
		select {
		case <-s.Context().Done():
			return s.Context().Err()
		case <-t.C:
		}
	}
}

// cmdGRPCServe — gRPC-сервер с mTLS; maxAge и grace == 0 — значения grpc-go по умолчанию (бесконечность).
func cmdGRPCServe(addr, cert, key, caPath string, maxAge, grace time.Duration) {
	c, err := tls.LoadX509KeyPair(cert, key)
	must(err)
	cfg := &tls.Config{Certificates: []tls.Certificate{c}, ClientAuth: tls.RequireAndVerifyClientCert,
		ClientCAs: readPool(caPath), MinVersion: tls.VersionTLS13}
	kp := keepalive.ServerParameters{}
	if maxAge > 0 {
		kp.MaxConnectionAge = maxAge
	}
	if grace > 0 {
		kp.MaxConnectionAgeGrace = grace
	}
	srv := grpc.NewServer(grpc.Creds(credentials.NewTLS(cfg)), grpc.KeepaliveParams(kp))
	healthpb.RegisterHealthServer(srv, tickHealth{})
	lis, err := net.Listen("tcp", addr)
	must(err)
	lis = logListener{lis}
	log.Printf("grpc-server %s: max-age=%s grace=%s", addr, maxAge, grace)
	must(srv.Serve(lis))
}

// logListener пишет в журнал сервера, когда соединение принято и когда закрыто:
// по журналу видно, сколько соединение прожило на стороне сервера.
type logListener struct{ net.Listener }

type logConn struct {
	net.Conn
	at   time.Time
	once sync.Once
}

func (l logListener) Accept() (net.Conn, error) {
	c, err := l.Listener.Accept()
	if err != nil {
		return nil, err
	}
	log.Printf("conn %s принято", c.RemoteAddr())
	return &logConn{Conn: c, at: time.Now()}, nil
}

func (c *logConn) Close() error {
	c.once.Do(func() {
		log.Printf("conn %s закрыто через %.3f с", c.RemoteAddr(), time.Since(c.at).Seconds())
	})
	return c.Conn.Close()
}

// grpcClass — короткий класс ошибки gRPC для фикстуры.
func grpcClass(err error) string {
	if err == nil {
		return ""
	}
	st, _ := status.FromError(err)
	m := strings.ToLower(st.Message())
	switch {
	case strings.Contains(m, "expired"):
		return st.Code().String() + ": сертификат истёк"
	case strings.Contains(m, "broken pipe") || strings.Contains(m, "reset by peer"):
		return st.Code().String() + ": соединение сброшено сервером"
	case strings.Contains(m, "bad certificate"):
		return st.Code().String() + ": сертификат отвергнут"
	case strings.Contains(m, "goaway") || strings.Contains(m, "closing") || strings.Contains(m, "eof"):
		return st.Code().String() + ": соединение закрыто сервером"
	}
	return st.Code().String()
}

// clientCreds — TLS клиента: корень стенда и пара сертификат + ключ из dir.
func clientCreds(pkiDir, dir string) credentials.TransportCredentials {
	c, err := tls.LoadX509KeyPair(filepath.Join(dir, "client.pem"), filepath.Join(dir, "client.key"))
	must(err)
	return credentials.NewTLS(&tls.Config{Certificates: []tls.Certificate{c}, RootCAs: readPool(filepath.Join(pkiDir, "root.pem")),
		MinVersion: tls.VersionTLS13})
}

// cmdStream — клиент orders с сертификатом на ttl: Watch на dur и Check раз в секунду через тот же ClientConn.
// В конце — Check через новый ClientConn тем же сертификатом.
func cmdStream(pkiDir, target string, ttl, dur time.Duration) map[string]any {
	inter := loadCA(pkiDir, "issuing")
	dir, err := os.MkdirTemp("", "stream")
	must(err)
	now := time.Now()
	cl := issue(leaf("orders", nil, now.Add(-time.Minute), now.Add(ttl)), newKey(), inter)
	writePEM(filepath.Join(dir, "client.pem"), "CERTIFICATE", cl.cert.Raw)
	appendPEM(filepath.Join(dir, "client.pem"), "CERTIFICATE", inter.cert.Raw)
	der, err := x509.MarshalPKCS8PrivateKey(cl.key)
	must(err)
	writePEM(filepath.Join(dir, "client.key"), "PRIVATE KEY", der)
	expiry := cl.cert.NotAfter

	conn, err := grpc.NewClient(target, grpc.WithTransportCredentials(clientCreds(pkiDir, dir)))
	must(err)
	defer conn.Close()
	hc := healthpb.NewHealthClient(conn)
	ctx, cancel := context.WithTimeout(context.Background(), dur)
	defer cancel()
	start := time.Now()
	sec := func(t time.Time) float64 { return float64(t.Sub(start).Milliseconds()) / 1000 }
	expiryS := sec(expiry)

	ws, err := hc.Watch(ctx, &healthpb.HealthCheckRequest{})
	must(err)
	var mu sync.Mutex
	ticks, ticksAfterExpiry := 0, 0
	lastTick, endS, endClass := 0.0, 0.0, ""
	done := make(chan struct{})
	go func() {
		defer close(done)
		for {
			_, err := ws.Recv()
			t := time.Now()
			mu.Lock()
			if err != nil {
				endS = sec(t)
				switch {
				case errors.Is(err, io.EOF):
					endClass = "EOF"
				case status.Code(err) == codes.DeadlineExceeded:
					endClass = "клиент: срок опроса вышел"
				default:
					endClass = grpcClass(err)
				}
				mu.Unlock()
				return
			}
			ticks++
			lastTick = sec(t)
			if t.After(expiry) {
				ticksAfterExpiry++
			}
			mu.Unlock()
		}
	}()

	checksOK, checksFail, okAfterExpiry := 0, 0, 0
	firstFail, failClasses, firstErr, expiredSeen := -1.0, map[string]bool{}, "", false
	tk := time.NewTicker(time.Second)
	for running := true; running; {
		select {
		case <-ctx.Done():
			running = false
		case t := <-tk.C:
			cctx, ccancel := context.WithTimeout(context.Background(), 2*time.Second)
			_, err := hc.Check(cctx, &healthpb.HealthCheckRequest{})
			ccancel()
			if err == nil {
				checksOK++
				if t.After(expiry) {
					okAfterExpiry++
				}
			} else {
				checksFail++
				failClasses[grpcClass(err)] = true
				expiredSeen = expiredSeen || strings.Contains(err.Error(), "expired certificate")
				if firstFail < 0 {
					firstFail, firstErr = sec(t), err.Error()
				}
			}
		}
	}
	tk.Stop()
	<-done

	// новое соединение тем же сертификатом — после окончания опроса. Отказ
	// рукопожатия клиент видит то алертом «expired certificate», то разрывом
	// (кто успел первым), поэтому до пяти попыток, пока ошибка не назовёт причину.
	var ferr error
	ferrText, freshAttempts := "", 0
	for freshAttempts < 5 {
		freshAttempts++
		fresh, err := grpc.NewClient(target, grpc.WithTransportCredentials(clientCreds(pkiDir, dir)))
		must(err)
		fctx, fcancel := context.WithTimeout(context.Background(), 3*time.Second)
		_, ferr = healthpb.NewHealthClient(fresh).Check(fctx, &healthpb.HealthCheckRequest{})
		fcancel()
		fresh.Close()
		if ferr == nil {
			break
		}
		ferrText = ferr.Error()
		if strings.Contains(ferrText, "expired certificate") {
			break
		}
	}

	cls := []string{}
	for k := range failClasses {
		cls = append(cls, k)
	}
	expiredSeen = expiredSeen || strings.Contains(ferrText, "expired certificate")
	return map[string]any{"cert_expiry_s": expiryS, "first_check_error": firstErr, "fresh_conn_error": ferrText, "expired_seen": expiredSeen, "ticks": ticks, "ticks_after_expiry": ticksAfterExpiry,
		"last_tick_s": lastTick, "stream_end_s": endS, "stream_end": endClass,
		"checks_ok": checksOK, "checks_fail": checksFail, "checks_ok_after_expiry": okAfterExpiry,
		"first_check_fail_s": firstFail, "check_fail_classes": cls,
		"fresh_conn_ok": ferr == nil, "fresh_conn_class": grpcClass(ferr), "fresh_attempts": freshAttempts}
}
