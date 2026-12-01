package com.example.photoviewer;

import android.os.Bundle;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.EdgeToEdge;
import androidx.appcompat.app.AppCompatActivity;

import com.google.android.material.appbar.MaterialToolbar;
import com.google.android.material.materialswitch.MaterialSwitch;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * FinalTerm 화면 ③ 이벤트 상세 (C2) - 푸시 알림을 누르면 이 화면으로 바로 열린다 (C5)
 *
 *  GET  /api_root/events/{id}/          이벤트 정보 (체류 시간, 상태, 확인 여부)
 *  GET  /api_root/events/{id}/images/   이미지 목록 · 획득 (대표 사진 + 연속 프레임, 박스)  ← 요구조건 3-2
 *  POST /api_root/events/{id}/ack/      확인 처리
 */
public class EventDetailActivity extends AppCompatActivity {
    public static final String EXTRA_EVENT_ID = "event_id";

    private TgApi api;
    private int eventId;
    private TgModels.Event event;
    private final List<TgModels.Frame> frames = new ArrayList<>();
    private int current = 0;
    private FrameView frameView;
    private TextView indicator, title, meta, badgeStatus, badgeAck;
    private Button btnAck;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        setContentView(R.layout.activity_event_detail);
        SystemBars.applyPadding(findViewById(R.id.root));
        api = new TgApi(this);
        eventId = getIntent().getIntExtra(EXTRA_EVENT_ID, -1);
        MaterialToolbar toolbar = findViewById(R.id.toolbar);
        toolbar.setNavigationOnClickListener(v -> finish());
        toolbar.setSubtitle("이벤트 #" + eventId);
        frameView = findViewById(R.id.frameView);
        indicator = findViewById(R.id.textIndicator);
        title = findViewById(R.id.textTitle);
        meta = findViewById(R.id.textMeta);
        badgeStatus = findViewById(R.id.badgeStatus);
        badgeAck = findViewById(R.id.badgeAck);
        btnAck = findViewById(R.id.btnAck);
        findViewById(R.id.btnPrev).setOnClickListener(v -> show(current - 1));
        findViewById(R.id.btnNext).setOnClickListener(v -> show(current + 1));
        ((MaterialSwitch) findViewById(R.id.switchBoxes)).setOnCheckedChangeListener(
                (b, on) -> frameView.setShowBoxes(on));
        btnAck.setOnClickListener(v -> toggleAck());
        load();
    }

    private void load() {
        TgApi.async(() -> {
            JSONObject ev = api.get("/api_root/events/" + eventId + "/");
            JSONArray imgs = new JSONArray(api.getRaw("/api_root/events/" + eventId + "/images/"));
            return new Object[]{ev, imgs};
        }, res -> {
            event = new TgModels.Event((JSONObject) res[0]);
            JSONArray imgs = (JSONArray) res[1];
            frames.clear();
            int cover = 0;
            for (int i = 0; i < imgs.length(); i++) {
                TgModels.Frame f = new TgModels.Frame(imgs.optJSONObject(i));
                if (f.cover) {
                    cover = i;
                }
                frames.add(f);
            }
            render();
            show(cover);
        }, e -> {
            title.setText("불러오기 실패");
            meta.setText(e.getMessage());
        });
    }

    private void render() {
        EventsActivity.badge(badgeStatus, event.active ? "진행 중" : "종료", event.active ? R.color.warn : R.color.muted);
        EventsActivity.badge(badgeAck, event.acknowledged ? "확인" : "미확인",
                event.acknowledged ? R.color.ok : R.color.pending);
        title.setText(event.title());
        meta.setText(String.format(Locale.KOREA,
                "track #%d · %s · 신뢰도 %.2f\n%s ~ %s\n체류 %s%s\n푸시 %s",
                event.trackId, event.deviceName, event.confidence,
                TgApi.shortTime(event.startedAt), event.endedAt == null ? "진행 중" : TgApi.clock(event.endedAt),
                event.dwellDisplay, event.endReason.isEmpty() ? "" : " (" + event.endReason + ")",
                event.pushStatus.isEmpty() ? "-" : event.pushStatus));
        btnAck.setText(event.acknowledged ? "확인 취소" : "확인 (Ack)");
    }

    private void show(int index) {
        if (frames.isEmpty()) {
            indicator.setText("사진 없음");
            return;
        }
        current = Math.max(0, Math.min(frames.size() - 1, index));
        TgModels.Frame f = frames.get(current);
        StringBuilder dots = new StringBuilder();
        for (int i = 0; i < frames.size(); i++) {
            dots.append(i == current ? "● " : "○ ");
        }
        indicator.setText(dots + "  " + (current + 1) + " / " + frames.size() + "\n"
                + TgApi.clock(f.capturedAt) + (f.cover ? " · 대표 사진" : ""));
        final int shown = current;
        TgApi.async(() -> ImageCache.get(this).load(f.image, ImageCache.ORIGINAL_MAX).bitmap, bm -> {
            if (shown == current) {
                frameView.setFrame(bm, f.dets, event == null ? -1 : event.trackId);
            }
        }, e -> indicator.setText("이미지 오류: " + e.getMessage()));
    }

    private void toggleAck() {
        if (event == null) {
            return;
        }
        boolean value = !event.acknowledged;
        btnAck.setEnabled(false);
        TgApi.async(() -> {
            JSONObject body = new JSONObject();
            body.put("acknowledged", value);
            return api.send("POST", "/api_root/events/" + eventId + "/ack/", body);
        }, res -> {
            btnAck.setEnabled(true);
            event = new TgModels.Event(res);
            render();
            Toast.makeText(this, value ? "확인 처리했습니다" : "확인을 취소했습니다", Toast.LENGTH_SHORT).show();
        }, e -> {
            btnAck.setEnabled(true);
            Toast.makeText(this, "실패: " + e.getMessage(), Toast.LENGTH_LONG).show();
        });
    }
}
