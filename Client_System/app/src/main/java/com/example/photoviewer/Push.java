package com.example.photoviewer;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.util.Log;

import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.app.TaskStackBuilder;
import androidx.core.content.ContextCompat;

import com.google.firebase.FirebaseApp;
import com.google.firebase.FirebaseOptions;
import com.google.firebase.messaging.FirebaseMessaging;

import org.json.JSONObject;

import java.util.Map;

/**
 * FinalTerm 푸시 알림 (C5, 자유 기능 F3 - 우선순위 3)
 *
 * Firebase 설정값은 저장소에 넣지 않고 Client_System/local.properties 에서 BuildConfig 로 읽는다.
 *   tg.fcm.appId / tg.fcm.apiKey / tg.fcm.projectId / tg.fcm.senderId
 * 값이 없으면 푸시만 꺼지고 나머지 기능은 그대로 동작한다 (홈 화면 10초 폴링 · 알림 바로 대체).
 *
 * 흐름 : 서버가 새 이벤트 저장 → FCM data 메시지 → TgMessagingService → 알림 표시
 *        → 알림 탭 → EventDetailActivity (해당 이벤트 상세) 로 바로 이동
 */
public final class Push {
    static final String CHANNEL = "intrusion";
    private static final String TAG = "TrackGuardPush";
    private static final String PREF = "push";

    private Push() {
    }

    public static boolean configured() {
        return !BuildConfig.FCM_APP_ID.isEmpty() && !BuildConfig.FCM_API_KEY.isEmpty()
                && !BuildConfig.FCM_PROJECT_ID.isEmpty();
    }

    /** google-services 플러그인 없이 BuildConfig 값으로 Firebase 를 초기화 */
    static boolean init(Context context) {
        if (!configured()) {
            return false;
        }
        if (FirebaseApp.getApps(context).isEmpty()) {
            FirebaseOptions options = new FirebaseOptions.Builder()
                    .setApplicationId(BuildConfig.FCM_APP_ID)
                    .setApiKey(BuildConfig.FCM_API_KEY)
                    .setProjectId(BuildConfig.FCM_PROJECT_ID)
                    .setGcmSenderId(BuildConfig.FCM_SENDER_ID)
                    .build();
            FirebaseApp.initializeApp(context.getApplicationContext(), options);
        }
        return true;
    }

    public static String status(Context context) {
        if (!configured()) {
            return "꺼짐 (Firebase 미설정 → 앱 폴링으로 대체)";
        }
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(context,
                Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            return "알림 권한 없음";
        }
        String token = context.getSharedPreferences(PREF, Context.MODE_PRIVATE).getString("registered", null);
        return token == null ? "등록 대기" : "등록됨";
    }

    public static void createChannel(Context context) {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel ch = new NotificationChannel(CHANNEL, "침입 감지", NotificationManager.IMPORTANCE_HIGH);
            ch.setDescription("TrackGuard 새 침입 이벤트");
            context.getSystemService(NotificationManager.class).createNotificationChannel(ch);
        }
    }

    /** 로그인 상태면 FCM 토큰을 받아 서버에 등록 (POST /api_root/push-tokens/) */
    public static void register(Context context) {
        if (!init(context) || !new AppSettings(context).isLoggedIn()) {
            return;
        }
        FirebaseMessaging.getInstance().getToken().addOnCompleteListener(task -> {
            if (task.isSuccessful() && task.getResult() != null) {
                sendToken(context.getApplicationContext(), task.getResult());
            } else {
                Log.w(TAG, "FCM token failed", task.getException());
            }
        });
    }

    static void sendToken(Context context, String token) {
        TgApi api = new TgApi(context);
        if (!api.isLoggedIn()) {
            return;
        }
        TgApi.async(() -> api.send("POST", "/api_root/push-tokens/",
                new JSONObject().put("token", token).put("platform", "android")), r ->
                context.getSharedPreferences(PREF, Context.MODE_PRIVATE).edit().putString("registered", token).apply(),
                e -> Log.w(TAG, "token register failed: " + e.getMessage()));
    }

    /** 로그아웃 시 서버에서 토큰 해제 (다른 사람이 로그인한 폰으로 알림이 가지 않게). 끝나면 done 실행 */
    public static void unregister(Context context, Runnable done) {
        String token = context.getSharedPreferences(PREF, Context.MODE_PRIVATE).getString("registered", null);
        context.getSharedPreferences(PREF, Context.MODE_PRIVATE).edit().remove("registered").apply();
        TgApi api = new TgApi(context);
        if (token == null || !api.isLoggedIn()) {
            done.run();
            return;
        }
        TgApi.async(() -> api.send("DELETE", "/api_root/push-tokens/" + token + "/", null),
                r -> done.run(), e -> done.run());
    }

    static void showEventNotification(Context context, Map<String, String> data) {
        String id = data.get("event_id");
        if (id == null) {
            return;
        }
        createChannel(context);
        Intent detail = new Intent(context, EventDetailActivity.class)
                .putExtra(EventDetailActivity.EXTRA_EVENT_ID, Integer.parseInt(id));
        PendingIntent pi = TaskStackBuilder.create(context)
                .addNextIntent(new Intent(context, HomeActivity.class))
                .addNextIntent(detail)
                .getPendingIntent(Integer.parseInt(id), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        NotificationCompat.Builder b = new NotificationCompat.Builder(context, CHANNEL)
                .setSmallIcon(android.R.drawable.ic_dialog_alert)
                .setContentTitle(data.get("title") != null ? data.get("title") : "침입 감지")
                .setContentText(data.get("body"))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setCategory(NotificationCompat.CATEGORY_ALARM)
                .setAutoCancel(true)
                .setContentIntent(pi);
        if (Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(context,
                Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) {
            NotificationManagerCompat.from(context).notify(Integer.parseInt(id), b.build());
        }
    }

    /** 앱이 꺼져 있을 때 시스템이 띄운 알림을 누른 경우 등 : 인텐트에 event_id 가 있으면 상세로 */
    static void openFromIntent(Activity activity, Intent intent) {
        if (intent == null || intent.getExtras() == null) {
            return;
        }
        Object raw = intent.getExtras().get("event_id");
        if (raw != null) {
            try {
                openEvent(activity, Integer.parseInt(raw.toString()));
            } catch (NumberFormatException ignored) {
                // 잘못된 값은 무시
            }
            intent.removeExtra("event_id");
        }
    }

    static void openEvent(Context context, int eventId) {
        context.startActivity(new Intent(context, EventDetailActivity.class)
                .putExtra(EventDetailActivity.EXTRA_EVENT_ID, eventId));
    }
}
