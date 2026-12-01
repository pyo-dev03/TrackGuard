package com.example.photoviewer;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * FinalTerm : TrackGuard 서버 REST API 호출 도우미 (요구조건 3-2 이미지 목록 · 획득 API 사용)
 *
 * 사용자 토큰(로그인으로 발급, Keystore 암호화 저장)을 'Authorization: Token' 헤더로 붙인다.
 * 네트워크는 백그라운드 스레드에서, 결과 콜백은 메인 스레드에서 실행한다.
 */
public final class TgApi {
    public interface Callback<T> {
        void onResult(T value);
    }

    public interface Call<T> {
        T run() throws Exception;
    }

    /** 서버가 4xx/5xx 로 응답 */
    public static class HttpError extends IOException {
        public final int code;
        public final String body;

        HttpError(int code, String body) {
            super(message(code, body));
            this.code = code;
            this.body = body;
        }

        private static String message(int code, String body) {
            if (code == 401) {
                return "로그인이 필요합니다 (메뉴 > 로그인 · 설정)";
            }
            if (code == 403) {
                return "권한이 없습니다";
            }
            if (code == 404) {
                return "찾을 수 없습니다";
            }
            String b = body == null ? "" : body;
            return "HTTP " + code + (b.isEmpty() ? "" : ": " + (b.length() > 160 ? b.substring(0, 160) : b));
        }
    }

    private static final ExecutorService POOL = Executors.newFixedThreadPool(3);
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private final AppSettings settings;

    public TgApi(Context context) {
        settings = new AppSettings(context);
    }

    public String server() {
        return settings.getServerUrl();
    }

    public boolean isLoggedIn() {
        return settings.isLoggedIn();
    }

    /** 상대 경로("/api_root/events/")나 서버가 준 절대 URL(next 커서) 모두 받음 */
    public String url(String path) {
        return path.startsWith("http") ? path : server() + path;
    }

    public JSONObject get(String path) throws IOException, JSONException {
        return new JSONObject(request("GET", path, null));
    }

    public String getRaw(String path) throws IOException {
        return request("GET", path, null);
    }

    public JSONObject send(String method, String path, JSONObject body) throws IOException, JSONException {
        String res = request(method, path, body == null ? null : body.toString());
        return res.isEmpty() ? new JSONObject() : new JSONObject(res);
    }

    private String request(String method, String path, String json) throws IOException {
        HttpURLConnection conn = (HttpURLConnection) new URL(url(path)).openConnection();
        try {
            // HttpURLConnection 은 PATCH 를 지원하지 않으므로 설정 변경은 전체를 보내는 PUT 을 쓴다
            conn.setRequestMethod(method);
            conn.setConnectTimeout(5000);
            conn.setReadTimeout(10000);
            conn.setRequestProperty("Accept", "application/json");
            String token = settings.getToken();
            if (token != null) {
                conn.setRequestProperty("Authorization", "Token " + token);
            }
            if (json != null) {
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json; charset=UTF-8");
                try (OutputStream out = conn.getOutputStream()) {
                    out.write(json.getBytes(StandardCharsets.UTF_8));
                }
            }
            int code = conn.getResponseCode();
            InputStream in = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            String body = in == null ? "" : new String(ImageCache.readAll(in), StandardCharsets.UTF_8);
            if (code >= 400) {
                throw new HttpError(code, body);
            }
            return body;
        } finally {
            conn.disconnect();
        }
    }

    /** 백그라운드 실행 후 메인 스레드로 결과/오류 전달 */
    public static <T> void async(Call<T> call, Callback<T> ok, Callback<Exception> err) {
        POOL.execute(() -> {
            try {
                T v = call.run();
                MAIN.post(() -> ok.onResult(v));
            } catch (Exception e) {
                if (err != null) {
                    MAIN.post(() -> err.onResult(e));
                }
            }
        });
    }

    /** "2026-12-01T21:04:12.877000+09:00" → "12-01 21:04:12" (minSdk 24 : java.time 미사용) */
    public static String shortTime(String iso) {
        if (iso == null || iso.length() < 19 || "null".equals(iso)) {
            return "-";
        }
        return iso.substring(5, 10) + " " + iso.substring(11, 19);
    }

    public static String clock(String iso) {
        if (iso == null || iso.length() < 19 || "null".equals(iso)) {
            return "-";
        }
        return iso.substring(11, 19);
    }
}
