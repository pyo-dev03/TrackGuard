package com.example.photoviewer;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** FinalTerm : 서버 JSON → 화면용 객체 (이벤트, 이벤트 이미지, 검출 박스, 장치) */
public final class TgModels {
    private TgModels() {
    }

    /** 검출 박스 (0~1 정규화 좌표) */
    public static class Det {
        public final int trackId;
        public final String label;
        public final double confidence;
        public final float x1, y1, x2, y2;

        Det(JSONObject o) {
            trackId = o.optInt("track_id", -1);
            label = o.optString("label");
            confidence = o.optDouble("confidence", 0);
            JSONArray b = o.optJSONArray("box");
            x1 = b == null ? 0 : (float) b.optDouble(0);
            y1 = b == null ? 0 : (float) b.optDouble(1);
            x2 = b == null ? 0 : (float) b.optDouble(2);
            y2 = b == null ? 0 : (float) b.optDouble(3);
        }
    }

    /** 이벤트 이미지 (대표 사진 / 연속 프레임) */
    public static class Frame {
        public final int index;
        public final boolean cover;
        public final String image;
        public final String thumbnail;
        public final String capturedAt;
        public final List<Det> dets = new ArrayList<>();

        public Frame(JSONObject o) {
            index = o.optInt("frame_index");
            cover = o.optBoolean("is_cover");
            image = o.optString("image");
            thumbnail = o.optString("thumbnail", image);
            capturedAt = o.optString("captured_at");
            JSONArray arr = o.optJSONArray("detections");
            for (int i = 0; arr != null && i < arr.length(); i++) {
                JSONObject d = arr.optJSONObject(i);
                if (d != null) {
                    dets.add(new Det(d));
                }
            }
        }
    }

    public static class Event {
        public final int id;
        public final int trackId;
        public final String label;
        public final String zone;
        public final String deviceName;
        public final double confidence;
        public final String startedAt;
        public final String endedAt;
        public final double dwellSec;
        public final String dwellDisplay;
        public final boolean active;
        public final String endReason;
        public boolean acknowledged;
        public final String pushStatus;
        public final int imageCount;
        public final Frame cover;

        public Event(JSONObject o) {
            id = o.optInt("id");
            trackId = o.optInt("track_id");
            label = o.optString("label");
            zone = o.optString("zone", "").isEmpty() ? "전체" : o.optString("zone");
            deviceName = o.optString("device_name");
            confidence = o.optDouble("confidence", 0);
            startedAt = o.optString("started_at");
            endedAt = o.isNull("ended_at") ? null : o.optString("ended_at");
            dwellSec = o.optDouble("dwell_sec", 0);
            dwellDisplay = o.optString("dwell_display");
            active = "active".equals(o.optString("status"));
            endReason = o.optString("end_reason");
            acknowledged = o.optBoolean("acknowledged");
            pushStatus = o.optString("push_status");
            imageCount = o.optInt("image_count");
            JSONObject c = o.optJSONObject("cover");
            cover = c == null ? null : new Frame(c);
        }

        public String title() {
            return label + " · " + zone;
        }
    }

    public static class Device {
        public final int id;
        public final String name;
        public final boolean online;
        public final String lastSeen;
        public final String snapshot;
        public final String snapshotAt;
        public final int eventCount;
        public final int activeEvents;
        public JSONObject config;

        public Device(JSONObject o) {
            id = o.optInt("id");
            name = o.optString("name");
            online = o.optBoolean("is_online");
            lastSeen = o.isNull("last_seen") ? null : o.optString("last_seen");
            snapshot = o.isNull("snapshot") ? null : o.optString("snapshot");
            snapshotAt = o.isNull("snapshot_at") ? null : o.optString("snapshot_at");
            eventCount = o.optInt("event_count");
            activeEvents = o.optInt("active_events");
            config = o.optJSONObject("config");
            if (config == null) {
                config = new JSONObject();
            }
        }

        public boolean armed() {
            return config.optBoolean("armed", true);
        }

        public String classesText() {
            JSONArray c = config.optJSONArray("classes");
            if (c == null || c.length() == 0) {
                return "전체 80종";
            }
            List<String> out = new ArrayList<>();
            for (int i = 0; i < c.length(); i++) {
                out.add(c.optString(i));
            }
            return android.text.TextUtils.join(", ", out);
        }

        public String scheduleText() {
            JSONObject s = config.optJSONObject("schedule");
            if (s == null || !s.optBoolean("enabled")) {
                return "항상";
            }
            JSONArray days = s.optJSONArray("days");
            StringBuilder d = new StringBuilder();
            String names = "월화수목금토일";
            for (int i = 0; days != null && i < days.length(); i++) {
                int k = days.optInt(i);
                if (k >= 0 && k < 7) {
                    d.append(names.charAt(k));
                }
            }
            return d + " " + s.optString("start") + "–" + s.optString("end");
        }

        public int zoneCount() {
            JSONArray z = config.optJSONArray("zones");
            return z == null ? 0 : z.length();
        }
    }
}
