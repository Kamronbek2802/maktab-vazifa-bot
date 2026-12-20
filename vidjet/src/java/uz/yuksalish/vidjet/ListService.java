package uz.yuksalish.vidjet;

import android.appwidget.AppWidgetManager;
import android.content.Context;
import android.content.Intent;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.StrikethroughSpan;
import android.view.View;
import android.widget.RemoteViews;
import android.widget.RemoteViewsService;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

public class ListService extends RemoteViewsService {
    @Override
    public RemoteViewsFactory onGetViewFactory(Intent intent) {
        return new F(getApplicationContext(), intent.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, 0));
    }

    static class F implements RemoteViewsFactory {
        final Context c;
        final int wid;
        final List<Object> rows = new ArrayList<>();     // String — guruh sarlavhasi, JSONObject — yozuv

        F(Context c, int wid) { this.c = c; this.wid = wid; }

        public void onCreate() { }
        public void onDestroy() { }
        public void onDataSetChanged() {
            rows.clear();
            JSONArray a = Api.data(c).optJSONArray("items");
            String sec = WidgetProvider.tab(c, wid);
            List<String> groups = new ArrayList<>();
            List<List<JSONObject>> by = new ArrayList<>();
            for (int n = 0; a != null && n < a.length(); n++) {
                JSONObject x = a.optJSONObject(n);
                if (x == null || !WidgetProvider.in(x, sec)) continue;
                String g = x.optString("g", "");
                int gi = groups.indexOf(g);
                if (gi < 0) { groups.add(g); by.add(new ArrayList<>()); gi = groups.size() - 1; }
                by.get(gi).add(x);
            }
            for (int gi = 0; gi < groups.size(); gi++) {
                if (!groups.get(gi).isEmpty()) rows.add(groups.get(gi) + " · " + by.get(gi).size());
                rows.addAll(by.get(gi));
            }
        }
        public int getCount() { return rows.size(); }
        public RemoteViews getLoadingView() { return null; }
        public int getViewTypeCount() { return 2; }
        public long getItemId(int i) { return i; }
        public boolean hasStableIds() { return false; }

        public RemoteViews getViewAt(int i) {
            if (i >= rows.size()) return new RemoteViews(c.getPackageName(), R.layout.grp);
            Object o = rows.get(i);
            if (o instanceof String) {
                RemoteViews g = new RemoteViews(c.getPackageName(), R.layout.grp);
                g.setTextViewText(R.id.g, (String) o);
                return g;
            }
            JSONObject x = (JSONObject) o;
            RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.row);
            String k = x.optString("k"), r = x.optString("r"), t = x.optString("t");
            boolean done = x.optInt("d") == 1;
            if (done) {
                SpannableString sp = new SpannableString(t);
                sp.setSpan(new StrikethroughSpan(), 0, t.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                v.setTextViewText(R.id.t, sp);
            } else v.setTextViewText(R.id.t, t);
            v.setTextColor(R.id.t, done ? 0xFF9A8B7A : 0xFF2A2118);
            v.setTextViewText(R.id.s, x.optString("s"));
            v.setTextViewText(R.id.r, r.isEmpty() ? "" : "💬 " + r);
            v.setViewVisibility(R.id.r, r.isEmpty() ? View.GONE : View.VISIBLE);
            JSONArray b = x.optJSONArray("b");
            if (b == null && !x.has("sec")) {               // eski server: tugmalar turiga qarab
                b = new JSONArray().put(new JSONArray().put("ok").put("✅"));
                if ("rev".equals(k)) b.put(new JSONArray().put("no").put("↩️"));
            }
            int[] ids = {R.id.ok, R.id.no};
            for (int n = 0; n < 2; n++) {
                JSONArray bt = b == null ? null : b.optJSONArray(n);
                v.setViewVisibility(ids[n], bt == null ? View.GONE : View.VISIBLE);
                if (bt == null) continue;
                v.setTextViewText(ids[n], bt.optString(1));
                v.setOnClickFillInIntent(ids[n], fill(x, bt.optString(0)));
            }
            v.setOnClickFillInIntent(R.id.card, fill(x, "open"));
            v.setViewVisibility(R.id.op, done ? View.GONE : View.VISIBLE);     // ↗ hali qilinmagan ish — bir bosishda o'sha joy ochiladi
            v.setOnClickFillInIntent(R.id.op, fill(x, "open"));
            return v;
        }

        static Intent fill(JSONObject x, String op) {
            JSONArray q = x.optJSONArray("q");
            return new Intent().putExtra("op", op).putExtra("k", x.optString("k")).putExtra("id", x.optString("id"))
                    .putExtra("t", x.optString("t")).putExtra("go", x.optString("go")).putExtra("q", q == null ? "" : q.toString());
        }
    }
}
