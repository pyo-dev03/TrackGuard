package com.example.photoviewer;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.util.TypedValue;
import android.view.View;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * FinalTerm 화면 ③ : 이벤트 프레임 + 검출 박스 오버레이.
 * 서버는 박스를 0~1 정규화 좌표로 주므로, 화면에 맞춰 그린 사진 영역(fit-center) 위에 비율로 그린다.
 * 이벤트의 대상(track ID 일치)은 빨간색, 함께 보인 다른 객체는 초록색.
 */
public class FrameView extends View {
    private Bitmap bitmap;
    private final List<TgModels.Det> dets = new ArrayList<>();
    private int targetTrack = -1;
    private boolean showBoxes = true;
    private final RectF dst = new RectF();
    private final Paint boxPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint labelBg = new Paint();
    private final Paint labelText = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint bitmapPaint = new Paint(Paint.FILTER_BITMAP_FLAG);

    public FrameView(Context context, AttributeSet attrs) {
        super(context, attrs);
        boxPaint.setStyle(Paint.Style.STROKE);
        labelText.setColor(Color.WHITE);
        labelText.setTextSize(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, 12,
                getResources().getDisplayMetrics()));
    }

    public void setFrame(Bitmap bm, List<TgModels.Det> boxes, int target) {
        bitmap = bm;
        dets.clear();
        if (boxes != null) {
            dets.addAll(boxes);
        }
        targetTrack = target;
        requestLayout(); // 사진 비율에 맞춰 높이 다시 계산
        invalidate();
    }

    public void setShowBoxes(boolean show) {
        showBoxes = show;
        invalidate();
    }

    @Override
    protected void onMeasure(int widthSpec, int heightSpec) {
        int w = MeasureSpec.getSize(widthSpec);
        float ratio = bitmap == null ? 0.75f : (float) bitmap.getHeight() / bitmap.getWidth();
        setMeasuredDimension(w, (int) (w * ratio));
    }

    @Override
    protected void onDraw(Canvas c) {
        super.onDraw(c);
        if (bitmap == null) {
            return;
        }
        float scale = Math.min((float) getWidth() / bitmap.getWidth(), (float) getHeight() / bitmap.getHeight());
        float w = bitmap.getWidth() * scale, h = bitmap.getHeight() * scale;
        float left = (getWidth() - w) / 2f, top = (getHeight() - h) / 2f;
        dst.set(left, top, left + w, top + h);
        c.drawBitmap(bitmap, null, dst, bitmapPaint);
        if (!showBoxes) {
            return;
        }
        float density = getResources().getDisplayMetrics().density;
        for (TgModels.Det d : dets) {
            boolean target = d.trackId == targetTrack;
            int color = target ? 0xFFE53935 : 0xFF4CAF50;
            boxPaint.setColor(color);
            boxPaint.setStrokeWidth((target ? 3 : 2) * density);
            RectF r = new RectF(left + d.x1 * w, top + d.y1 * h, left + d.x2 * w, top + d.y2 * h);
            c.drawRect(r, boxPaint);
            String label = String.format(Locale.US, "#%d %s %.2f", d.trackId, d.label, d.confidence);
            float tw = labelText.measureText(label) + 8 * density;
            float th = labelText.getTextSize() + 6 * density;
            float ly = Math.max(top, r.top - th);
            labelBg.setColor(color);
            c.drawRect(r.left, ly, r.left + tw, ly + th, labelBg);
            c.drawText(label, r.left + 4 * density, ly + th - 4 * density, labelText);
        }
    }
}
