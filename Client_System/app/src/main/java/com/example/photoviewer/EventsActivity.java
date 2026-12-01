package com.example.photoviewer;

import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.activity.EdgeToEdge;
import androidx.annotation.NonNull;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import com.google.android.material.appbar.MaterialToolbar;
import com.google.android.material.chip.Chip;
import com.google.android.material.chip.ChipGroup;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * FinalTerm 화면 ② 이벤트 타임라인 (C1, 요구조건 3-1 Image list view · 3-2 목록 API 사용)
 *
 * GET /api_root/events/?status=active|unacked=1&device=&page_size=20  → {next, results}
 *  - 커서 페이지 : 끝까지 스크롤하면 next URL 로 다음 페이지를 이어 붙인다 (무한 스크롤)
 *    새 이벤트가 계속 들어와도 offset 방식처럼 항목이 밀리거나 중복되지 않음
 *  - 진행 중 이벤트가 있으면 10초마다 첫 페이지를 다시 받아 체류 시간을 갱신
 */
public class EventsActivity extends AppCompatActivity {
    public static final String EXTRA_FILTER = "filter";
    public static final String EXTRA_DEVICE = "device";

    private TgApi api;
    private final EventAdapter adapter = new EventAdapter();
    private SwipeRefreshLayout swipe;
    private TextView textStatus;
    private String filter = "";
    private int deviceId = -1;
    private String nextUrl = null;
    private boolean loading = false;
    private int generation = 0; // 필터를 바꾸면 이전 요청 결과를 버리기 위한 번호
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable autoRefresh = new Runnable() {
        @Override
        public void run() {
            if (adapter.hasActive()) {
                loadFirst(false);
            }
            handler.postDelayed(this, 10_000);
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        setContentView(R.layout.activity_events);
        SystemBars.applyPadding(findViewById(R.id.root));
        api = new TgApi(this);
        MaterialToolbar toolbar = findViewById(R.id.toolbar);
        toolbar.setNavigationOnClickListener(v -> finish());
        filter = getIntent().getStringExtra(EXTRA_FILTER) == null ? "" : getIntent().getStringExtra(EXTRA_FILTER);
        deviceId = getIntent().getIntExtra(EXTRA_DEVICE, -1);
        if (deviceId > 0) {
            toolbar.setSubtitle("장치 #" + deviceId);
        }
        textStatus = findViewById(R.id.textStatus);
        swipe = findViewById(R.id.swipeRefresh);
        swipe.setOnRefreshListener(() -> loadFirst(true));

        ChipGroup chips = findViewById(R.id.chips);
        String[][] options = {{"전체", ""}, {"진행 중", "active"}, {"미확인", "unacked"}, {"person", "label:person"},
                {"car", "label:car"}};
        for (String[] o : options) {
            Chip chip = new Chip(this);
            chip.setText(o[0]);
            chip.setCheckable(true);
            chip.setCheckedIconVisible(false);
            chip.setChecked(o[1].equals(filter));
            chip.setOnClickListener(v -> {
                filter = o[1];
                for (int i = 0; i < chips.getChildCount(); i++) {
                    ((Chip) chips.getChildAt(i)).setChecked(chips.getChildAt(i) == v);
                }
                loadFirst(true);
            });
            chips.addView(chip);
        }

        RecyclerView rv = findViewById(R.id.recycler);
        LinearLayoutManager lm = new LinearLayoutManager(this);
        rv.setLayoutManager(lm);
        rv.setAdapter(adapter);
        rv.addOnScrollListener(new RecyclerView.OnScrollListener() {
            @Override
            public void onScrolled(@NonNull RecyclerView r, int dx, int dy) {
                if (dy > 0 && !loading && nextUrl != null
                        && lm.findLastVisibleItemPosition() >= adapter.getItemCount() - 4) {
                    loadMore();
                }
            }
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        loadFirst(true); // 상세 화면에서 확인(Ack) 후 돌아오면 반영
        handler.postDelayed(autoRefresh, 10_000);
    }

    @Override
    protected void onPause() {
        super.onPause();
        handler.removeCallbacks(autoRefresh);
    }

    private String firstUrl() {
        StringBuilder q = new StringBuilder("/api_root/events/?page_size=20");
        if ("active".equals(filter)) {
            q.append("&status=active");
        } else if ("unacked".equals(filter)) {
            q.append("&unacked=1");
        } else if (filter.startsWith("label:")) {
            q.append("&label=").append(filter.substring(6));
        }
        if (deviceId > 0) {
            q.append("&device=").append(deviceId);
        }
        return q.toString();
    }

    private void loadFirst(boolean showSpinner) {
        final int gen = ++generation;
        loading = true;
        swipe.setRefreshing(showSpinner);
        TgApi.async(() -> api.get(firstUrl()), page -> {
            if (gen != generation) {
                return;
            }
            loading = false;
            swipe.setRefreshing(false);
            adapter.set(parse(page));
            nextUrl = page.isNull("next") ? null : page.optString("next");
            textStatus.setText(adapter.getItemCount() == 0 ? "이벤트가 없습니다." :
                    adapter.getItemCount() + "건" + (nextUrl != null ? " · 아래로 스크롤하면 더 불러옵니다" : ""));
        }, e -> {
            loading = false;
            swipe.setRefreshing(false);
            textStatus.setText("불러오기 실패: " + e.getMessage());
        });
    }

    private void loadMore() {
        final int gen = generation;
        loading = true;
        textStatus.setText("더 불러오는 중…");
        TgApi.async(() -> api.get(nextUrl), page -> {
            if (gen != generation) {
                return;
            }
            loading = false;
            adapter.add(parse(page));
            nextUrl = page.isNull("next") ? null : page.optString("next");
            textStatus.setText(adapter.getItemCount() + "건" + (nextUrl == null ? " · 마지막" : ""));
        }, e -> {
            loading = false;
            textStatus.setText("불러오기 실패: " + e.getMessage());
        });
    }

    private static List<TgModels.Event> parse(JSONObject page) {
        List<TgModels.Event> out = new ArrayList<>();
        JSONArray arr = page.optJSONArray("results");
        for (int i = 0; arr != null && i < arr.length(); i++) {
            out.add(new TgModels.Event(arr.optJSONObject(i)));
        }
        return out;
    }

    static void badge(TextView v, String text, int colorRes) {
        v.setText(text);
        v.setBackgroundResource(R.drawable.bg_badge);
        v.setBackgroundTintList(ColorStateList.valueOf(ContextCompat.getColor(v.getContext(), colorRes)));
    }

    private class EventAdapter extends RecyclerView.Adapter<EventAdapter.Holder> {
        private final List<TgModels.Event> items = new ArrayList<>();

        void set(List<TgModels.Event> list) {
            items.clear();
            items.addAll(list);
            notifyDataSetChanged();
        }

        void add(List<TgModels.Event> list) {
            int start = items.size();
            items.addAll(list);
            notifyItemRangeInserted(start, list.size());
        }

        boolean hasActive() {
            for (TgModels.Event e : items) {
                if (e.active) {
                    return true;
                }
            }
            return false;
        }

        @NonNull
        @Override
        public Holder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            return new Holder(LayoutInflater.from(parent.getContext()).inflate(R.layout.item_event, parent, false));
        }

        @Override
        public void onBindViewHolder(@NonNull Holder h, int position) {
            TgModels.Event e = items.get(position);
            badge(h.status, e.active ? "진행 중" : "종료", e.active ? R.color.warn : R.color.muted);
            badge(h.ack, e.acknowledged ? "확인" : "미확인", e.acknowledged ? R.color.ok : R.color.pending);
            h.title.setText(e.title() + "  #" + e.trackId);
            h.dwell.setText("체류 " + e.dwellDisplay + " · 신뢰도 " + String.format(java.util.Locale.US, "%.2f",
                    e.confidence));
            h.meta.setText(TgApi.shortTime(e.startedAt) + " · " + e.deviceName + " · 사진 " + e.imageCount + "장");
            h.thumb.setImageDrawable(null);
            h.thumb.setTag(e.id);
            if (e.cover != null) {
                String url = e.cover.thumbnail;
                TgApi.async(() -> ImageCache.get(EventsActivity.this).load(url, 360).bitmap, (Bitmap bm) -> {
                    if (Integer.valueOf(e.id).equals(h.thumb.getTag())) {
                        h.thumb.setImageBitmap(bm);
                    }
                }, null);
            }
            h.itemView.setOnClickListener(v -> startActivity(new Intent(EventsActivity.this,
                    EventDetailActivity.class).putExtra(EventDetailActivity.EXTRA_EVENT_ID, e.id)));
        }

        @Override
        public int getItemCount() {
            return items.size();
        }

        class Holder extends RecyclerView.ViewHolder {
            final ImageView thumb;
            final TextView status, ack, title, dwell, meta;

            Holder(View v) {
                super(v);
                thumb = v.findViewById(R.id.imageThumb);
                status = v.findViewById(R.id.badgeStatus);
                ack = v.findViewById(R.id.badgeAck);
                title = v.findViewById(R.id.textTitle);
                dwell = v.findViewById(R.id.textDwell);
                meta = v.findViewById(R.id.textMeta);
            }
        }
    }
}
