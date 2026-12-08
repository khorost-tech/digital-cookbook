package mtls;

import com.sun.net.httpserver.HttpsConfigurator;
import com.sun.net.httpserver.HttpsExchange;
import com.sun.net.httpserver.HttpsParameters;
import com.sun.net.httpserver.HttpsServer;

import javax.net.ssl.*;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.*;
import java.security.cert.*;
import java.security.cert.Certificate;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.*;

/**
 * mTLS-сервер на JDK без зависимостей — пара к Go-серверу стенда security/mtls.
 *
 * <pre>
 * java mtls.MtlsServer --cert server.pem --key server.key --ca root.pem
 *     [--allow spiffe://…] [--crl crl.pem] [--reload] [--port 8443]
 * </pre>
 *
 * --allow — проверка identity в обработчике: чужой SPIFFE ID получает 403
 * после рукопожатия (так её обычно и делают в Java-приложении, на уровне
 * фильтра). --crl — проверка отзыва PKIXRevocationChecker'ом: только лист,
 * только CRL, без OCSP. --reload — свой X509KeyManager, который перечитывает
 * файлы сертификата при изменении.
 */
public final class MtlsServer {
    public static void main(String[] args) throws Exception {
        Map<String, String> a = new HashMap<>();
        for (int i = 0; i < args.length; i++) {
            if (args[i].equals("--reload")) a.put("reload", "1");
            else a.put(args[i].substring(2), args[++i]);
        }
        Path cert = Path.of(a.get("cert")), key = Path.of(a.get("key"));
        X509KeyManager km = a.containsKey("reload") ? new ReloadingKeyManager(cert, key) : staticKeyManager(cert, key);
        TrustManager[] tms = trustManagers(Path.of(a.get("ca")), a.get("crl"));

        SSLContext ctx = SSLContext.getInstance("TLSv1.3");
        ctx.init(new KeyManager[]{km}, tms, null);
        HttpsServer srv = HttpsServer.create(new InetSocketAddress(Integer.parseInt(a.getOrDefault("port", "8443"))), 64);
        srv.setHttpsConfigurator(new HttpsConfigurator(ctx) {
            @Override
            public void configure(HttpsParameters p) {
                SSLParameters sp = ctx.getDefaultSSLParameters();
                sp.setNeedClientAuth(true);
                sp.setProtocols(new String[]{"TLSv1.3"});
                p.setSSLParameters(sp);
            }
        });
        String allow = a.get("allow");
        srv.createContext("/", ex -> {
            X509Certificate peer = (X509Certificate) ((HttpsExchange) ex).getSSLSession().getPeerCertificates()[0];
            String id = spiffeId(peer);
            boolean ok = allow == null || Arrays.asList(allow.split(",")).contains(id);
            byte[] body = (ok ? "{\"server\":\"java\",\"peer\":\"" + id + "\"}" : "{\"error\":\"identity not allowed\"}")
                    .getBytes(StandardCharsets.UTF_8);
            ex.getResponseHeaders().set("Content-Type", "application/json");
            ex.sendResponseHeaders(ok ? 200 : 403, body.length);
            ex.getResponseBody().write(body);
            ex.close();
        });
        srv.start();
        System.err.println("java-server: allow=" + allow + " crl=" + a.get("crl") + " reload=" + a.containsKey("reload"));
    }

    static String spiffeId(X509Certificate c) {
        try {
            if (c.getSubjectAlternativeNames() == null) return "";
            for (List<?> san : c.getSubjectAlternativeNames()) {
                if ((Integer) san.get(0) == 6 && san.get(1).toString().startsWith("spiffe://")) return san.get(1).toString();
            }
        } catch (CertificateParsingException e) {
            throw new IllegalStateException(e);
        }
        return "";
    }

    static TrustManager[] trustManagers(Path ca, String crl) throws Exception {
        CertificateFactory cf = CertificateFactory.getInstance("X.509");
        Set<TrustAnchor> anchors = new HashSet<>();
        for (Certificate c : readCerts(ca)) anchors.add(new TrustAnchor((X509Certificate) c, null));
        PKIXBuilderParameters params = new PKIXBuilderParameters(anchors, new X509CertSelector());
        if (crl == null) {
            params.setRevocationEnabled(false); // как по умолчанию у JSSE
        } else {
            Collection<CRL> crls = new ArrayList<>();
            try (InputStream in = Files.newInputStream(Path.of(crl))) {
                crls.add(cf.generateCRL(in));
            }
            params.addCertStore(CertStore.getInstance("Collection", new CollectionCertStoreParameters(crls)));
            PKIXRevocationChecker rc = (PKIXRevocationChecker) CertPathValidator.getInstance("PKIX").getRevocationChecker();
            rc.setOptions(EnumSet.of(PKIXRevocationChecker.Option.PREFER_CRLS, PKIXRevocationChecker.Option.NO_FALLBACK,
                    PKIXRevocationChecker.Option.ONLY_END_ENTITY));
            params.addCertPathChecker(rc);
            params.setRevocationEnabled(true);
        }
        TrustManagerFactory tmf = TrustManagerFactory.getInstance("PKIX");
        tmf.init(new CertPathTrustManagerParameters(params));
        return tmf.getTrustManagers();
    }

    static List<Certificate> readCerts(Path p) throws Exception {
        return new ArrayList<>(CertificateFactory.getInstance("X.509").generateCertificates(new ByteArrayInputStream(Files.readAllBytes(p))));
    }

    static PrivateKey readKey(Path p) throws Exception {
        String pem = Files.readString(p).replaceAll("-----[A-Z ]+-----", "").replaceAll("\\s", "");
        return KeyFactory.getInstance("EC").generatePrivate(new PKCS8EncodedKeySpec(Base64.getDecoder().decode(pem)));
    }

    /** Сертификат читается один раз при старте — как в KeyStore, загруженном в SSLContext. */
    static X509KeyManager staticKeyManager(Path cert, Path key) throws Exception {
        KeyStore ks = KeyStore.getInstance("PKCS12");
        ks.load(null, null);
        ks.setKeyEntry("server", readKey(key), new char[0], readCerts(cert).toArray(new Certificate[0]));
        KeyManagerFactory kmf = KeyManagerFactory.getInstance("PKIX");
        kmf.init(ks, new char[0]);
        return (X509KeyManager) kmf.getKeyManagers()[0];
    }

    /** Перечитывает пару при изменении файлов; при ошибке загрузки оставляет прежнюю. */
    static final class ReloadingKeyManager extends X509ExtendedKeyManager {
        private final Path cert, key;
        private String stamp = "";
        private X509Certificate[] chain;
        private PrivateKey pk;

        ReloadingKeyManager(Path cert, Path key) throws Exception {
            this.cert = cert;
            this.key = key;
            load();
        }

        private synchronized void load() {
            try {
                String st = Files.getLastModifiedTime(cert) + "|" + Files.size(cert) + "|" + Files.getLastModifiedTime(key) + "|" + Files.size(key);
                if (st.equals(stamp)) return;
                X509Certificate[] c = readCerts(cert).toArray(new X509Certificate[0]);
                PrivateKey k = readKey(key);
                chain = c;
                pk = k;
                stamp = st;
            } catch (Exception e) {
                if (chain == null) throw new IllegalStateException(e);
            }
        }

        @Override public String chooseEngineServerAlias(String t, Principal[] i, SSLEngine e) { load(); return "server"; }
        @Override public String chooseServerAlias(String t, Principal[] i, Socket s) { load(); return "server"; }
        @Override public synchronized X509Certificate[] getCertificateChain(String alias) { return chain; }
        @Override public synchronized PrivateKey getPrivateKey(String alias) { return pk; }
        @Override public String[] getServerAliases(String t, Principal[] i) { return new String[]{"server"}; }
        @Override public String[] getClientAliases(String t, Principal[] i) { return null; }
        @Override public String chooseClientAlias(String[] t, Principal[] i, Socket s) { return null; }
    }
}
