package com.example.photoviewer;

import android.app.TimePickerDialog;
import android.os.Bundle;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.EdgeToEdge;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;

import com.google.android.material.appbar.MaterialToolbar;
import com.google.android.material.chip.Chip;
import com.google.android.material.chip.ChipGroup;
import com.google.android.material.materialswitch.MaterialSwitch;
import com.google.android.material.slider.Slider;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * FinalTerm 경비 모드 제어 (C4, 자유 기능 F2 원격 설정)
 * 명령행 인자를 바꿔 Edge 를 다시 실행하던 공통평가 02 와 달리, 앱에서 바꾼 값이
 * PUT /api_root/devices/{id}/config/ → Edge ConfigSync(ETag 폴링) 로 재시작 없이 반영된다.
 */
public class DeviceSettingsActivity extends AppCompatActivity {
    public static final String EXTRA_DEVICE = "device";
    static final String[] COCO = {"person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
            "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog",
            "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie",
            "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
            "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl",
            "banana", "apple", "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake",
            "chair", "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote",
            "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
            "scissors", "teddy bear", "hair drier", "toothbrush"};

    private TgApi api;
    private int deviceId;
    private JSONObject config;
    private MaterialSwitch switchArmed, switchSchedule;
    private ChipGroup chipDays, chipClasses;
    private Button btnStart, btnEnd;
    private Slider slider;
    private TextView textConf;
    private final List<String> classes = new ArrayList<>();
    private String start = "00:00", end = "23:59";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        setContentView(R.layout.activity_device_settings);
        SystemBars.applyPadding(findViewById(R.id.root));
        api = new TgApi(this);
        deviceId = getIntent().getIntExtra(EXTRA_DEVICE, -1);
        MaterialToolbar toolbar = findViewById(R.id.toolbar);
        toolbar.setNavigationOnClickListener(v -> finish());
        switchArmed = findViewById(R.id.switchArmed);
        switchSchedule = findViewById(R.id.switchSchedule);
        chipDays = findViewById(R.id.chipDays);
        chipClasses = findViewById(R.id.chipClasses);
        btnStart = findViewById(R.id.btnStart);
        btnEnd = findViewById(R.id.btnEnd);
        slider = findViewById(R.id.sliderConf);
        textConf = findViewById(R.id.textConf);
        slider.addOnChangeListener((s, v, user) -> textConf.setText(String.format(Locale.US, "최소 신뢰도 %.2f", v)));
        String days = "월화수목금토일";
        for (int i = 0; i < 7; i++) {
            Chip c = new Chip(this);
            c.setText(String.valueOf(days.charAt(i)));
            c.setCheckable(true);
            c.setTag(i);
            chipDays.addView(c);
        }
        btnStart.setOnClickListener(v -> pickTime(true));
        btnEnd.setOnClickListener(v -> pickTime(false));
        findViewById(R.id.btnClasses).setOnClickListener(v -> pickClasses());
        findViewById(R.id.btnSave).setOnClickListener(v -> save());
        load();
    }

    private void load() {
        TgApi.async(() -> api.get("/api_root/devices/" + deviceId + "/config/"), res -> {
            ((MaterialToolbar) findViewById(R.id.toolbar)).setSubtitle(res.optString("name"));
            config = res.optJSONObject("config");
            switchArmed.setChecked(config.optBoolean("armed", true));
            JSONObject s = config.optJSONObject("schedule");
            if (s != null) {
                switchSchedule.setChecked(s.optBoolean("enabled"));
                start = s.optString("start", "00:00");
                end = s.optString("end", "23:59");
                JSONArray d = s.optJSONArray("days");
                for (int i = 0; i < chipDays.getChildCount(); i++) {
                    Chip c = (Chip) chipDays.getChildAt(i);
                    boolean on = false;
                    for (int k = 0; d != null && k < d.length(); k++) {
                        on |= d.optInt(k) == (int) c.getTag();
                    }
                    c.setChecked(on);
                }
            }
            classes.clear();
            JSONArray c = config.optJSONArray("classes");
            for (int i = 0; c != null && i < c.length(); i++) {
                classes.add(c.optString(i));
            }
            float conf = (float) config.optDouble("min_conf", 0.4);
            slider.setValue(Math.max(0.1f, Math.min(0.9f, Math.round(conf * 20) / 20f)));
            textConf.setText(String.format(Locale.US, "최소 신뢰도 %.2f", slider.getValue()));
            renderTimes();
            renderClasses();
        }, e -> Toast.makeText(this, "불러오기 실패: " + e.getMessage(), Toast.LENGTH_LONG).show());
    }

    private void renderTimes() {
        btnStart.setText("시작 " + start);
        btnEnd.setText("끝 " + end);
    }

    private void renderClasses() {
        chipClasses.removeAllViews();
        if (classes.isEmpty()) {
            Chip all = new Chip(this);
            all.setText("전체 80종");
            chipClasses.addView(all);
        }
        for (String name : classes) {
            Chip chip = new Chip(this);
            chip.setText(name);
            chip.setCloseIconVisible(true);
            chip.setOnCloseIconClickListener(v -> {
                classes.remove(name);
                renderClasses();
            });
            chipClasses.addView(chip);
        }
    }

    private void pickTime(boolean isStart) {
        String[] hm = (isStart ? start : end).split(":");
        new TimePickerDialog(this, (view, h, m) -> {
            String v = String.format(Locale.US, "%02d:%02d", h, m);
            if (isStart) {
                start = v;
            } else {
                end = v;
            }
            renderTimes();
        }, Integer.parseInt(hm[0]) % 24, Integer.parseInt(hm[1]), true).show();
    }

    private void pickClasses() {
        boolean[] checked = new boolean[COCO.length];
        for (int i = 0; i < COCO.length; i++) {
            checked[i] = classes.contains(COCO[i]);
        }
        new AlertDialog.Builder(this)
                .setTitle("감지 대상 클래스")
                .setMultiChoiceItems(COCO, checked, (d, which, on) -> checked[which] = on)
                .setPositiveButton("확인", (d, w) -> {
                    classes.clear();
                    for (int i = 0; i < COCO.length; i++) {
                        if (checked[i]) {
                            classes.add(COCO[i]);
                        }
                    }
                    renderClasses();
                })
                .setNegativeButton("취소", null)
                .show();
    }

    private void save() {
        if (config == null) {
            return;
        }
        TgApi.async(() -> {
            JSONObject cfg = new JSONObject(config.toString());
            cfg.put("armed", switchArmed.isChecked());
            cfg.put("classes", new JSONArray(classes));
            cfg.put("min_conf", Math.round(slider.getValue() * 100) / 100.0);
            JSONArray days = new JSONArray();
            for (int i = 0; i < chipDays.getChildCount(); i++) {
                Chip c = (Chip) chipDays.getChildAt(i);
                if (c.isChecked()) {
                    days.put((int) c.getTag());
                }
            }
            cfg.put("schedule", new JSONObject().put("enabled", switchSchedule.isChecked()).put("days", days)
                    .put("start", start).put("end", end));
            cfg.remove("snapshot_requested_at");
            return api.send("PUT", "/api_root/devices/" + deviceId + "/config/", cfg);
        }, res -> {
            config = res.optJSONObject("config");
            Toast.makeText(this, "저장했습니다. Edge 에 몇 초 안에 반영됩니다.", Toast.LENGTH_LONG).show();
            finish();
        }, e -> Toast.makeText(this, "저장 실패: " + e.getMessage(), Toast.LENGTH_LONG).show());
    }
}
