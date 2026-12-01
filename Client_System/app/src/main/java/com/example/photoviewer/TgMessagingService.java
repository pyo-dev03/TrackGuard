package com.example.photoviewer;

import androidx.annotation.NonNull;

import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;

/** FinalTerm C5 : FCM 수신 → 알림 표시 (data 메시지라 앱이 백그라운드여도 이 메서드가 호출됨) */
public class TgMessagingService extends FirebaseMessagingService {
    @Override
    public void onNewToken(@NonNull String token) {
        Push.sendToken(getApplicationContext(), token);
    }

    @Override
    public void onMessageReceived(@NonNull RemoteMessage message) {
        if ("event".equals(message.getData().get("type"))) {
            Push.showEventNotification(getApplicationContext(), message.getData());
        }
    }
}
