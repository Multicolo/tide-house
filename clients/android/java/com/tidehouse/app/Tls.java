package com.tidehouse.app;

import java.net.HttpURLConnection;
import java.net.URL;
import java.security.cert.X509Certificate;

import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSession;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/**
 * 面板常用 IP + 域名证书的组合。用 IP 访问时证书必然对不上主机名，
 * 这里只对 IP 放开校验；域名照常校验。
 */
public final class Tls {
    private Tls() {}

    public static void apply(HttpURLConnection conn, String url) {
        try {
            if (!(conn instanceof HttpsURLConnection)) return;
            String host = new URL(url).getHost();
            if (host == null) return;
            boolean ip = host.matches("[0-9.]+") || host.contains(":");
            if (!ip) return;
            HttpsURLConnection h = (HttpsURLConnection) conn;
            h.setSSLSocketFactory(insecureFactory());
            h.setHostnameVerifier(new HostnameVerifier() {
                public boolean verify(String h2, SSLSession s) {
                    return true;
                }
            });
        } catch (Exception ignored) {
        }
    }

    private static SSLSocketFactory insecureFactory() throws Exception {
        TrustManager[] trustAll = new TrustManager[]{new X509TrustManager() {
            public void checkClientTrusted(X509Certificate[] chain, String authType) {}
            public void checkServerTrusted(X509Certificate[] chain, String authType) {}
            public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
        }};
        SSLContext ctx = SSLContext.getInstance("TLS");
        ctx.init(null, trustAll, new java.security.SecureRandom());
        return ctx.getSocketFactory();
    }
}
