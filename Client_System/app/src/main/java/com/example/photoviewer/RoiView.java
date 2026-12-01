package com.example.photoviewer;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.util.TypedValue;
import android.view.MotionEvent;
import android.view.View;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * FinalTerm 화면 ④ ROI 편집기 (C3) : 카메라 최신 프레임 위에 손가락으로 다각형을 그린다.
 * 꼭짓점은 사진 영역 기준 0~1 정규화 좌표로 저장 → 카메라 해상도와 무관하게 Edge 가 그대로 사용.
 * 마지막(편집 중) 구역에 탭한 위치가 꼭짓점으로 추가된다.
 */
public class RoiView extends View {
    public static class Zone {
        public String name;
        public final List<float[]> points = new ArrayList<>();

        Zone(String name) {
            this.name = name;
        }
    }

    public interface OnChange {
        void onChange();
    }

    private Bitmap bitmap;
    private final List<Zone> zones = new ArrayList<>();
    private final RectF img = new RectF();
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint stroke = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint dot = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint hint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private OnChange listener;

    public RoiView(Context context, AttributeSet attrs) {
        super(context, attrs);
        fill.setColor(0x40FFC107);
        stroke.setColor(0xFFFFC107);
        stroke.setStyle(Paint.Style.STROKE);
        stroke.setStrokeWidth(dp(2.5f));
        dot.setColor(0xFFFFC107);
        text.setColor(Color.WHITE);
        text.setTextSize(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, 14, getResources().getDisplayMetrics()));
        text.setShadowLayer(dp(2), 0, 0, Color.BLACK);
        hint.setColor(0xFFBBBBBB);
        hint.setTextSize(text.getTextSize());
        hint.setTextAlign(Paint.Align.CENTER);
    }

    private float dp(float v) {
        return v * getResources().getDisplayMetrics().density;
    }

    public void setOnChange(OnChange l) {
        listener = l;
    }

    public void setBitmap(Bitmap bm) {
        bitmap = bm;
        requestLayout();
        invalidate();
    }

    public List<Zone> zones() {
        return zones;
    }

    public void setZones(JSONArray arr) {
        zones.clear();
        for (int i = 0; arr != null && i < arr.length(); i++) {
            JSONObject z = arr.optJSONObject(i);
            if (z == null) {
                continue;
            }
            Zone zone = new Zone(z.optString("name", "구역" + (i + 1)));
            JSONArray pts = z.optJSONArray("points");
            for (int k = 0; pts != null && k < pts.length(); k++) {
                JSONArray p = pts.optJSONArray(k);
                if (p != null) {
                    zone.points.add(new float[]{(float) p.optDouble(0), (float) p.optDouble(1)});
                }
            }
            zones.add(zone);
        }
        invalidate();
    }

    /** 꼭짓점 3개 이상인 구역만 내보냄 */
    public JSONArray toJson() throws JSONException {
        JSONArray out = new JSONArray();
        for (Zone z : zones) {
            if (z.points.size() < 3) {
                continue;
            }
            JSONArray pts = new JSONArray();
            for (float[] p : z.points) {
                pts.put(new JSONArray().put(Math.round(p[0] * 1e4) / 1e4).put(Math.round(p[1] * 1e4) / 1e4));
            }
            out.put(new JSONObject().put("name", z.name).put("points", pts));
        }
        return out;
    }

    public void newZone(String name) {
        zones.add(new Zone(name));
        changed();
    }

    public void undo() {
        if (zones.isEmpty()) {
            return;
        }
        Zone last = zones.get(zones.size() - 1);
        if (!last.points.isEmpty()) {
            last.points.remove(last.points.size() - 1);
        }
        if (last.points.isEmpty()) {
            zones.remove(zones.size() - 1);
        }
        changed();
    }

    public void clear() {
        zones.clear();
        changed();
    }

    private void changed() {
        invalidate();
        if (listener != null) {
            listener.onChange();
        }
    }

    @Override
    protected void onMeasure(int widthSpec, int heightSpec) {
        int w = MeasureSpec.getSize(widthSpec);
        float ratio = bitmap == null ? 9f / 16f : (float) bitmap.getHeight() / bitmap.getWidth();
        setMeasuredDimension(w, (int) (w * ratio));
    }

    @Override
    public boolean onTouchEvent(MotionEvent e) {
        if (e.getAction() == MotionEvent.ACTION_DOWN) {
            return true;
        }
        if (e.getAction() != MotionEvent.ACTION_UP || img.width() <= 0) {
            return false;
        }
        float x = (e.getX() - img.left) / img.width();
        float y = (e.getY() - img.top) / img.height();
        if (x < 0 || x > 1 || y < 0 || y > 1) {
            return false;
        }
        if (zones.isEmpty()) {
            zones.add(new Zone("구역1"));
        }
        zones.get(zones.size() - 1).points.add(new float[]{x, y});
        changed();
        performClick();
        return true;
    }

    @Override
    public boolean performClick() {
        return super.performClick();
    }

    @Override
    protected void onDraw(Canvas c) {
        super.onDraw(c);
        if (bitmap != null) {
            float s = Math.min((float) getWidth() / bitmap.getWidth(), (float) getHeight() / bitmap.getHeight());
            float w = bitmap.getWidth() * s, h = bitmap.getHeight() * s;
            img.set((getWidth() - w) / 2f, (getHeight() - h) / 2f, (getWidth() + w) / 2f, (getHeight() + h) / 2f);
            c.drawBitmap(bitmap, null, img, null);
        } else {
            img.set(0, 0, getWidth(), getHeight());
            c.drawColor(0xFF222222);
            c.drawText("스냅샷 없음 - '스냅샷 새로 고침'을 누르세요", getWidth() / 2f, getHeight() / 2f, hint);
        }
        for (Zone z : zones) {
            if (z.points.isEmpty()) {
                continue;
            }
            Path path = new Path();
            for (int i = 0; i < z.points.size(); i++) {
                float px = img.left + z.points.get(i)[0] * img.width();
                float py = img.top + z.points.get(i)[1] * img.height();
                if (i == 0) {
                    path.moveTo(px, py);
                } else {
                    path.lineTo(px, py);
                }
                c.drawCircle(px, py, dp(5), dot);
            }
            if (z.points.size() >= 3) {
                path.close();
                c.drawPath(path, fill);
            }
            c.drawPath(path, stroke);
            float[] p0 = z.points.get(0);
            c.drawText(z.name, img.left + p0[0] * img.width() + dp(8), img.top + p0[1] * img.height() - dp(8), text);
        }
    }
}
