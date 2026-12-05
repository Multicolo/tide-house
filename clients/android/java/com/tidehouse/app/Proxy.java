package com.tidehouse.app;

import java.io.ByteArrayOutputStream;
import android.os.Build;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 手机端本地代理：127.0.0.1:8718 -> AstrBot 面板。
 * localhost 是安全上下文，WebView 才会给摄像头/麦克风；登录 cookie 由这里保管。
 */
public class Proxy {
    public static final int PORT = 8718;
    private static final Pattern COOKIE = Pattern.compile("astrbot_dashboard_jwt=([^;]+)");

    private final ServerSocket server;
    private volatile String base = "https://39.106.37.44:8443";
    private volatile String token = "";
    private volatile String pagePath = "";
    private volatile boolean running = true;
    private final String deviceId;

    public Proxy() throws IOException {
        server = new ServerSocket(PORT, 20, java.net.InetAddress.getByName("127.0.0.1"));
        // 设备能力契约要求稳定 id：同一 ROM 上不变，换系统会变（后续可改 ANDROID_ID）
        String seed = Build.FINGERPRINT + "|" + Build.MODEL + "|" + Build.DEVICE;
        deviceId = "android-" + Integer.toHexString(seed.hashCode());
    }

    public void start() {
        Thread t = new Thread(new Runnable() {
            public void run() {
                while (running) {
                    try {
                        final Socket s = server.accept();
                        new Thread(new Runnable() {
                            public void run() { handle(s); }
                        }).start();
                    } catch (IOException ignored) {
                    }
                }
            }
        }, "tidehouse-proxy");
        t.setDaemon(true);
        t.start();
    }

    public void stop() {
        running = false;
        try { server.close(); } catch (IOException ignored) {}
    }

    private void handle(Socket socket) {
        try (Socket s = socket) {
            s.setSoTimeout(60000);
            InputStream in = s.getInputStream();
            OutputStream out = s.getOutputStream();
            String head = readHead(in);
            if (head == null || head.isEmpty()) return;
            String[] lines = head.split("\r\n");
            String[] first = lines[0].split(" ");
            if (first.length < 2) return;
            String method = first[0];
            String target = first[1];
            Map<String, String> headers = new LinkedHashMap<>();
            int contentLength = 0;
            for (int i = 1; i < lines.length; i++) {
                int p = lines[i].indexOf(':');
                if (p <= 0) continue;
                String k = lines[i].substring(0, p).trim().toLowerCase(Locale.ROOT);
                String v = lines[i].substring(p + 1).trim();
                headers.put(k, v);
                if (k.equals("content-length")) {
                    try { contentLength = Integer.parseInt(v); } catch (Exception ignored) {}
                }
            }
            byte[] body = contentLength > 0 ? readN(in, contentLength) : new byte[0];

            if (target.startsWith("/local/login") && method.equals("POST")) {
                login(out, new String(body, StandardCharsets.UTF_8));
                return;
            }
            if (target.startsWith("/local/logout")) {
                token = ""; pagePath = "";
                redirect(out, "/");
                return;
            }
            if (target.equals("/") || target.equals("/index.html")) {
                if (token.isEmpty()) {
                    html(out, 200, loginPage(base, ""));
                } else if (pagePath.isEmpty()) {
                    html(out, 200, loginPage(base, "登录成功但没拿到页面地址，请重试"));
                } else {
                    redirect(out, pagePath);
                }
                return;
            }
            forward(out, method, target, headers, body);
        } catch (Exception ignored) {
        }
    }

    // ---------------------------------------------------------------- 登录
    private void login(OutputStream out, String form) throws IOException {
        Map<String, String> f = parseForm(form);
        base = f.getOrDefault("base", base).trim();
        if (base.endsWith("/")) base = base.substring(0, base.length() - 1);
        String user = f.getOrDefault("username", "").trim();
        String pass = f.getOrDefault("password", "");
        if (user.isEmpty() || pass.isEmpty()) {
            html(out, 200, loginPage(base, "用户名和密码都要填"));
            return;
        }
        try {
            URL url = new URL(base + "/api/auth/login");
            HttpURLConnection c = (HttpURLConnection) url.openConnection();
            Tls.apply(c, base + "/api/auth/login");
            c.setRequestMethod("POST");
            c.setConnectTimeout(15000);
            c.setReadTimeout(25000);
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            String json = "{\"username\":\"" + esc(user) + "\",\"password\":\"" + esc(pass) + "\"}";
            c.getOutputStream().write(json.getBytes(StandardCharsets.UTF_8));
            int code = c.getResponseCode();
            String cookie = c.getHeaderField("Set-Cookie");
            if (cookie == null) cookie = "";
            String text = new String(readAll(code < 400 ? c.getInputStream() : c.getErrorStream()), StandardCharsets.UTF_8);
            Matcher m = COOKIE.matcher(cookie);
            if (m.find()) {
                token = m.group(1);
            } else {
                Matcher t = Pattern.compile("\"token\"\\s*:\\s*\"([^\"]+)\"").matcher(text);
                if (t.find()) token = t.group(1);
            }
            if (token.isEmpty()) {
                String msg = "";
                Matcher mm = Pattern.compile("\"message\"\\s*:\\s*\"([^\"]*)\"").matcher(text);
                if (mm.find()) msg = mm.group(1);
                if (msg.isEmpty()) msg = "HTTP " + code;
                html(out, 200, loginPage(base, "登录失败：" + msg));
                return;
            }
            fetchPagePath();
            announceCaps();
            redirect(out, pagePath.isEmpty() ? "/" : pagePath);
        } catch (Exception e) {
            html(out, 200, loginPage(base, "连不上面板：" + e.getMessage()));
        }
    }

    /** 把本机能力报给插件（设备能力契约）；失败不影响登录与页面。 */
    private void announceCaps() {
        try {
            URL url = new URL(base + "/api/v1/plugins/extensions/astrbot_plugin_tide_house/house/device/hello");
            HttpURLConnection c = (HttpURLConnection) url.openConnection();
            Tls.apply(c, url.toString());
            c.setRequestMethod("POST");
            c.setConnectTimeout(6000);
            c.setReadTimeout(8000);
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            c.setRequestProperty("Cookie", "astrbot_dashboard_jwt=" + token);
            String body = "{\"id\":\"" + esc(deviceId) + "\",\"platform\":\"android\",\"label\":\""
                    + esc(Build.MODEL) + "\",\"caps\":[\"camera\",\"mic\"]}";
            c.getOutputStream().write(body.getBytes(StandardCharsets.UTF_8));
            c.getResponseCode();
        } catch (Exception ignored) {
            // 上报是加分项，不该拦住用户进页面
        }
    }

    private void fetchPagePath() throws IOException {
        String json = get(base + "/api/v1/plugins/astrbot_plugin_tide_house/views/house");
        Matcher m = Pattern.compile("\"content_path\"\\s*:\\s*\"([^\"]+)\"").matcher(json);
        if (m.find()) pagePath = m.group(1).replace("\\/", "/");
    }

    // ---------------------------------------------------------------- 转发
    private void forward(OutputStream out, String method, String target,
                         Map<String, String> headers, byte[] body) throws IOException {
        if (token.isEmpty()) {
            redirect(out, "/");
            return;
        }
        String url = base + target;
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        Tls.apply(c, url);
        c.setRequestMethod(method);
        c.setConnectTimeout(15000);
        c.setReadTimeout(120000);
        c.setInstanceFollowRedirects(false);
        c.setRequestProperty("Cookie", "astrbot_dashboard_jwt=" + token);
        String ct = headers.get("content-type");
        if (ct != null) c.setRequestProperty("Content-Type", ct);
        if (body.length > 0) {
            c.setDoOutput(true);
            c.getOutputStream().write(body);
        }
        int code = c.getResponseCode();
        if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
            String loc = c.getHeaderField("Location");
            if (loc != null && loc.startsWith(base)) loc = loc.substring(base.length());
            redirect(out, loc == null ? "/" : loc);
            return;
        }
        InputStream is = code >= 400 ? c.getErrorStream() : c.getInputStream();
        byte[] data = is == null ? new byte[0] : readAll(is);
        String type = c.getContentType();
        if (type == null) type = "application/octet-stream";
        write(out, code, type, data);
    }

    private String get(String url) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        Tls.apply(c, url);
        c.setConnectTimeout(15000);
        c.setReadTimeout(30000);
        c.setRequestProperty("Cookie", "astrbot_dashboard_jwt=" + token);
        return new String(readAll(c.getInputStream()), StandardCharsets.UTF_8);
    }

    // ---------------------------------------------------------------- HTTP 小工具
    private static String readHead(InputStream in) throws IOException {
        ByteArrayOutputStream buf = new ByteArrayOutputStream();
        int prev3 = -1, prev2 = -1, prev1 = -1, cur;
        while ((cur = in.read()) != -1) {
            buf.write(cur);
            if (prev3 == '\r' && prev2 == '\n' && prev1 == '\r' && cur == '\n') break;
            prev3 = prev2; prev2 = prev1; prev1 = cur;
            if (buf.size() > 65536) break;
        }
        return new String(buf.toByteArray(), StandardCharsets.ISO_8859_1);
    }

    private static byte[] readN(InputStream in, int n) throws IOException {
        byte[] b = new byte[n];
        int off = 0;
        while (off < n) {
            int r = in.read(b, off, n - off);
            if (r < 0) break;
            off += r;
        }
        return b;
    }

    private static byte[] readAll(InputStream in) throws IOException {
        if (in == null) return new byte[0];
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int r;
        while ((r = in.read(buf)) > 0) out.write(buf, 0, r);
        return out.toByteArray();
    }

    private static void write(OutputStream out, int code, String type, byte[] data) throws IOException {
        String head = "HTTP/1.1 " + code + " OK\r\nContent-Type: " + type +
                "\r\nContent-Length: " + data.length +
                "\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n";
        out.write(head.getBytes(StandardCharsets.ISO_8859_1));
        out.write(data);
        out.flush();
    }

    private static void html(OutputStream out, int code, String body) throws IOException {
        write(out, code, "text/html; charset=utf-8", body.getBytes(StandardCharsets.UTF_8));
    }

    private static void redirect(OutputStream out, String to) throws IOException {
        String head = "HTTP/1.1 302 Found\r\nLocation: " + to + "\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
        out.write(head.getBytes(StandardCharsets.ISO_8859_1));
        out.flush();
    }

    private static Map<String, String> parseForm(String s) {
        Map<String, String> m = new LinkedHashMap<>();
        for (String kv : s.split("&")) {
            int p = kv.indexOf('=');
            if (p <= 0) continue;
            try {
                m.put(java.net.URLDecoder.decode(kv.substring(0, p), "UTF-8"),
                        java.net.URLDecoder.decode(kv.substring(p + 1), "UTF-8"));
            } catch (Exception ignored) {}
        }
        return m;
    }

    private static String esc(String s) {
        return s.replace("\\", "\\\\").replace("\"", "\\\"");
    }

    private static String loginPage(String base, String error) {
        return LoginPage.render(base, "", false, error);
    }
}
