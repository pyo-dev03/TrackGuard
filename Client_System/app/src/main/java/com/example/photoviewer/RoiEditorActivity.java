package com.example.photoviewer;

import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.widget.EditText;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.EdgeToEdge;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;

import com.google.android.material.appbar.MaterialToolbar;

import org.json.JSONObject;

/**
 * FinalTerm 화면 ④ ROI 편집기 (C3, 자유 기능 F2)
 *
 *  GET  /api_root/devices/{id}/                  현재 ROI · 스냅샷 URL
 *  POST /api_root/devices/{id}/snapshot/request/ 스냅샷 새로 고침 요청 → Edge 가 다음 폴링 때 최신 프레임 업로드
 *  GET  /api_root/devices/{id}/snapshot/         새 스냅샷이 올라왔는지 2초 간격 확인
 *  PUT  /api_root/devices/{id}/config/           저장 → Edge 가 ETag 폴링으로 재시작 없이 반영
 */
public class RoiEditorActivity extends AppCompatActivity {
    public static final String EXTRA_DEVICE = "device";

    private TgApi api;
    private int deviceId;
    private RoiView roiView;
    private TextView info;
    private String snapshotAt;
    private final Handler handler = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        setContentView(R.layout.activity_roi_editor);
        SystemBars.applyPadding(findViewById(R.id.root));
        api = new TgApi(this);
        deviceId = getIntent().getIntExtra(EXTRA_DEVICE, -1);
        MaterialToolbar toolbar = findViewById(R.id.toolbar);
        toolbar.setNavigationOnClickListener(v -> finish());
        roiView = findViewById(R.id.roiView);
        info = findViewById(R.id.textInfo);
        roiView.setOnChange(this::updateInfo);
        findViewById(R.id.btnNewZone).setOnClickListener(v -> askZoneName());
        findViewById(R.id.btnUndo).setOnClickListener(v -> roiView.undo());
        findViewById(R.id.btnClear).setOnClickListener(v -> roiView.clear());
        findViewById(R.id.btnSnapshot).setOnClickListener(v -> requestSnapshot());
        findViewById(R.id.btnSave).setOnClickListener(v -> save());
        load();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        handler.removeCallbacksAndMessages(null);
    }

    private void load() {
        TgApi.async(() -> api.get("/api_root/devices/" + deviceId + "/"), d -> {
            TgModels.Device device = new TgModels.Device(d);
            ((MaterialToolbar) findViewById(R.id.toolbar)).setSubtitle(device.name);
            roiView.setZones(device.config.optJSONArray("zones"));
            snapshotAt = device.snapshotAt;
            loadSnapshot(device.snapshot, device.snapshotAt);
            updateInfo();
        }, e -> info.setText("불러오기 실패: " + e.getMessage()));
    }

    private void loadSnapshot(String url, String at) {
        if (url == null) {
            info.setText("스냅샷이 없습니다. Edge 가 실행 중이면 '스냅샷 새로 고침'을 누르세요.");
            return;
        }
        // 같은 주소에 새 파일이 덮어써지므로 시각을 붙여 이미지 캐시가 예전 사진을 주지 않게 한다
        String key = url + (url.contains("?") ? "&" : "?") + "t=" + at;
        TgApi.async(() -> ImageCache.get(this).load(key, ImageCache.ORIGINAL_MAX).bitmap, bm -> {
            roiView.setBitmap(bm);
            updateInfo();
        }, e -> info.setText("스냅샷 오류: " + e.getMessage()));
    }

    private void updateInfo() {
        int complete = 0, total = roiView.zones().size();
        for (RoiView.Zone z : roiView.zones()) {
            if (z.points.size() >= 3) {
                complete++;
            }
        }
        info.setText("구역 " + complete + "개" + (total > complete ? " (꼭짓점 3개 미만 " + (total - complete) + "개는 저장 안 됨)" : "")
                + " · 스냅샷 " + TgApi.shortTime(snapshotAt));
    }

    private void askZoneName() {
        EditText input = new EditText(this);
        input.setText("구역" + (roiView.zones().size() + 1));
        new AlertDialog.Builder(this)
                .setTitle("새 구역 이름 (예: 현관, 주차장)")
                .setView(input)
                .setPositiveButton("추가", (d, w) -> {
                    String name = input.getText().toString().trim();
                    roiView.newZone(name.isEmpty() ? "구역" + (roiView.zones().size() + 1) : name);
                })
                .setNegativeButton("취소", null)
                .show();
    }

    private void requestSnapshot() {
        info.setText("스냅샷 요청 중… (Edge 가 다음 설정 조회 때 업로드)");
        TgApi.async(() -> api.send("POST", "/api_root/devices/" + deviceId + "/snapshot/request/", null),
                r -> pollSnapshot(0), e -> info.setText("요청 실패: " + e.getMessage()));
    }

    private void pollSnapshot(int attempt) {
        if (attempt >= 15) {
            info.setText("30초 안에 새 스냅샷이 오지 않았습니다. Edge 가 실행 중인지 확인하세요.");
            return;
        }
        handler.postDelayed(() -> TgApi.async(() -> api.get("/api_root/devices/" + deviceId + "/snapshot/"), s -> {
            String at = s.isNull("snapshot_at") ? null : s.optString("snapshot_at");
            if (at != null && !at.equals(snapshotAt)) {
                snapshotAt = at;
                loadSnapshot(s.optString("snapshot"), at);
                Toast.makeText(this, "새 스냅샷을 받았습니다", Toast.LENGTH_SHORT).show();
            } else {
                info.setText("새 스냅샷 기다리는 중… " + (attempt + 1) * 2 + "초");
                pollSnapshot(attempt + 1);
            }
        }, e -> pollSnapshot(attempt + 1)), 2000);
    }

    private void save() {
        TgApi.async(() -> {
            JSONObject current = api.get("/api_root/devices/" + deviceId + "/config/").getJSONObject("config");
            current.put("zones", roiView.toJson());
            current.remove("snapshot_requested_at");
            return api.send("PUT", "/api_root/devices/" + deviceId + "/config/", current);
        }, res -> {
            Toast.makeText(this, "저장했습니다. Edge 에 몇 초 안에 반영됩니다.", Toast.LENGTH_LONG).show();
            roiView.setZones(res.optJSONObject("config") == null ? null
                    : res.optJSONObject("config").optJSONArray("zones"));
            updateInfo();
        }, e -> Toast.makeText(this, "저장 실패: " + e.getMessage(), Toast.LENGTH_LONG).show());
    }
}
