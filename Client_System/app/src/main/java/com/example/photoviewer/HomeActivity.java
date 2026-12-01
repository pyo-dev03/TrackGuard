package com.example.photoviewer;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.LayoutInflater;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.EdgeToEdge;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.NonNull;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import com.google.android.material.appbar.MaterialToolbar;
import com.google.android.material.materialswitch.MaterialSwitch;
import com.google.android.material.snackbar.Snackbar;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * FinalTerm 화면 ① 홈 · 장치 (C4 경비 모드 제어, C6 장치 관리)
 *  - 요약 : 진행 중 / 미확인 / 오늘 이벤트 수 (GET /api_root/events/summary/) → 누르면 타임라인 필터
 *  - 장치 : 온라인 상태 · 마지막 접속, 경비 모드 토글 (PUT /api_root/devices/{id}/config/ → Edge 5초 안 반영)
 *  - 10초마다 요약을 다시 받아 새 이벤트가 있으면 알림 바 표시 (푸시가 꺼져 있어도 놓치지 않도록)
 */
public class HomeActivity extends AppCompatActivity {
    private static final long POLL_MS = 10_000;

    private TgApi api;
    private MaterialToolbar toolbar;
    private SwipeRefreshLayout swipe;
    private TextView textActive, textUnacked, textToday, textStatus, textEmpty;
    private DeviceAdapter adapter;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private int latestId = -1;
    private final Runnable poll = new Runnable() {
        @Override
        public void run() {
            loadSummary();
            handler.postDelayed(this, POLL_MS);
        }
    };

    private final ActivityResultLauncher<String> notifPermission =
            registerForActivityResult(new ActivityResultContracts.RequestPermission(), granted -> Push.register(this));

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        setContentView(R.layout.activity_home);
        SystemBars.applyPadding(findViewById(R.id.root));
        api = new TgApi(this);
        toolbar = findViewById(R.id.toolbar);
        setSupportActionBar(toolbar);
        swipe = findViewById(R.id.swipeRefresh);
        swipe.setOnRefreshListener(this::reload);
        textActive = findViewById(R.id.textActive);
        textUnacked = findViewById(R.id.textUnacked);
        textToday = findViewById(R.id.textToday);
        textStatus = findViewById(R.id.textStatus);
        textEmpty = findViewById(R.id.textEmpty);
        RecyclerView rv = findViewById(R.id.recyclerDevices);
        rv.setLayoutManager(new LinearLayoutManager(this));
        adapter = new DeviceAdapter();
        rv.setAdapter(adapter);

        findViewById(R.id.btnTimeline).setOnClickListener(v -> openEvents(null, -1));
        findViewById(R.id.cardActive).setOnClickListener(v -> openEvents("active", -1));
        findViewById(R.id.cardUnacked).setOnClickListener(v -> openEvents("unacked", -1));
        findViewById(R.id.cardToday).setOnClickListener(v -> openEvents(null, -1));

        Push.createChannel(this);
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this,
                Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            notifPermission.launch(Manifest.permission.POST_NOTIFICATIONS);
        } else {
            Push.register(this);
        }
        Push.openFromIntent(this, getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        Push.openFromIntent(this, intent);
    }

    @Override
    protected void onResume() {
        super.onResume();
        toolbar.setSubtitle(api.server() + (api.isLoggedIn() ? "" : "  ·  로그인 필요"));
        reload();
        handler.postDelayed(poll, POLL_MS);
    }

    @Override
    protected void onPause() {
        super.onPause();
        handler.removeCallbacks(poll);
    }

    @Override
    public boolean onCreateOptionsMenu(Menu menu) {
        menu.add(0, 1, 0, "Image Blog (공통평가 02)");
        menu.add(0, 2, 1, R.string.menu_settings);
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem item) {
        if (item.getItemId() == 1) {
            startActivity(new Intent(this, MainActivity.class));
            return true;
        } else if (item.getItemId() == 2) {
            startActivity(new Intent(this, SettingsActivity.class));
            return true;
        }
        return super.onOptionsItemSelected(item);
    }

    private void openEvents(String filter, int deviceId) {
        Intent i = new Intent(this, EventsActivity.class);
        if (filter != null) {
            i.putExtra(EventsActivity.EXTRA_FILTER, filter);
        }
        if (deviceId > 0) {
            i.putExtra(EventsActivity.EXTRA_DEVICE, deviceId);
        }
        startActivity(i);
    }

    private void reload() {
        if (!api.isLoggedIn()) {
            swipe.setRefreshing(false);
            textStatus.setText("메뉴 > 로그인 · 설정에서 서버에 로그인하세요.");
            return;
        }
        loadSummary();
        swipe.setRefreshing(true);
        TgApi.async(() -> {
            JSONArray arr = new JSONArray(api.getRaw("/api_root/devices/"));
            List<TgModels.Device> out = new ArrayList<>();
            for (int i = 0; i < arr.length(); i++) {
                out.add(new TgModels.Device(arr.getJSONObject(i)));
            }
            return out;
        }, devices -> {
            swipe.setRefreshing(false);
            adapter.set(devices);
            textEmpty.setVisibility(devices.isEmpty() ? View.VISIBLE : View.GONE);
        }, e -> {
            swipe.setRefreshing(false);
            textStatus.setText("장치 목록 오류: " + e.getMessage());
        });
    }

    private void loadSummary() {
        if (!api.isLoggedIn()) {
            return;
        }
        TgApi.async(() -> api.get("/api_root/events/summary/"), s -> {
            textActive.setText(String.valueOf(s.optInt("active")));
            textUnacked.setText(String.valueOf(s.optInt("unacked")));
            textToday.setText(String.valueOf(s.optInt("today")));
            int latest = s.optInt("latest_id", 0);
            if (latestId >= 0 && latest > latestId) { // 앱이 켜져 있는 동안 새 이벤트
                Snackbar.make(findViewById(R.id.root), "새 침입 이벤트가 있습니다", Snackbar.LENGTH_LONG)
                        .setAction("보기", v -> Push.openEvent(this, latest)).show();
            }
            latestId = latest;
            textStatus.setText("갱신 " + new java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.KOREA)
                    .format(new java.util.Date()) + " · 푸시 " + Push.status(this));
        }, e -> textStatus.setText("요약 오류: " + e.getMessage()));
    }

    /** 경비 모드 토글 : 현재 설정 전체를 PUT (스냅샷 요청 시각은 서버가 보존) */
    private void setArmed(TgModels.Device d, boolean armed, MaterialSwitch sw) {
        sw.setEnabled(false);
        TgApi.async(() -> {
            JSONObject cfg = new JSONObject(d.config.toString());
            cfg.put("armed", armed);
            cfg.remove("snapshot_requested_at");
            return api.send("PUT", "/api_root/devices/" + d.id + "/config/", cfg);
        }, res -> {
            sw.setEnabled(true);
            d.config = res.optJSONObject("config");
            Toast.makeText(this, d.name + " 경비 모드 " + (armed ? "ON" : "OFF") + " (Edge 에 곧 반영)",
                    Toast.LENGTH_SHORT).show();
        }, e -> {
            sw.setEnabled(true);
            sw.setChecked(!armed);
            Toast.makeText(this, "변경 실패: " + e.getMessage(), Toast.LENGTH_LONG).show();
        });
    }

    private class DeviceAdapter extends RecyclerView.Adapter<DeviceAdapter.Holder> {
        private final List<TgModels.Device> items = new ArrayList<>();

        void set(List<TgModels.Device> list) {
            items.clear();
            items.addAll(list);
            notifyDataSetChanged();
        }

        @NonNull
        @Override
        public Holder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            return new Holder(LayoutInflater.from(parent.getContext()).inflate(R.layout.item_device, parent, false));
        }

        @Override
        public void onBindViewHolder(@NonNull Holder h, int position) {
            TgModels.Device d = items.get(position);
            h.name.setText(d.name);
            h.online.setText(d.online ? "● 온라인" : "○ 오프라인 · 마지막 접속 " + TgApi.shortTime(d.lastSeen));
            h.online.setTextColor(ContextCompat.getColor(HomeActivity.this, d.online ? R.color.ok : R.color.muted));
            h.info.setText("스케줄 " + d.scheduleText() + "\n대상 " + d.classesText() + " · ROI "
                    + (d.zoneCount() == 0 ? "화면 전체" : d.zoneCount() + "개 구역")
                    + "\n이벤트 " + d.eventCount + (d.activeEvents > 0 ? " (진행 중 " + d.activeEvents + ")" : ""));
            h.armed.setOnCheckedChangeListener(null);
            h.armed.setChecked(d.armed());
            h.armed.setOnCheckedChangeListener((b, checked) -> setArmed(d, checked, h.armed));
            h.roi.setOnClickListener(v -> startActivity(new Intent(HomeActivity.this, RoiEditorActivity.class)
                    .putExtra(RoiEditorActivity.EXTRA_DEVICE, d.id)));
            h.settings.setOnClickListener(v -> startActivity(new Intent(HomeActivity.this,
                    DeviceSettingsActivity.class).putExtra(DeviceSettingsActivity.EXTRA_DEVICE, d.id)));
            h.events.setOnClickListener(v -> openEvents(null, d.id));
        }

        @Override
        public int getItemCount() {
            return items.size();
        }

        class Holder extends RecyclerView.ViewHolder {
            final TextView name, online, info;
            final MaterialSwitch armed;
            final Button roi, settings, events;

            Holder(View v) {
                super(v);
                name = v.findViewById(R.id.textName);
                online = v.findViewById(R.id.textOnline);
                info = v.findViewById(R.id.textInfo);
                armed = v.findViewById(R.id.switchArmed);
                roi = v.findViewById(R.id.btnRoi);
                settings = v.findViewById(R.id.btnSettings);
                events = v.findViewById(R.id.btnEvents);
            }
        }
    }
}
