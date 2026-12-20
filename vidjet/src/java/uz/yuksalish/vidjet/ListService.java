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
import java.util.Collections;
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
        final List<Object> rows = new ArrayList<>();     // JSONObject — yozuv, "!…" — «Hozir» belgisi, boshqa String — guruh sarlavhasi
        boolean line;                                    // vaqt chizig'i (kecha, bugun, ertaga)

        F(Context c, int wid) { this.c = c; this.wid = wid; }

        public void onCreate() { }
        public void onDestroy() { }
        public void onDataSetChanged() {
            rows.clear();
            JSONObject d = Api.data(c);
            JSONArray a = d.optJSONArray("items");
            String sec = WidgetProvider.tab(c, wid), hm = d.optString("hm");
            line = "kbe".contains(sec);
            List<JSONObject> x1 = new ArrayList<>(), x2 = new ArrayList<>(), x3 = new ArrayList<>();      // vaqtli/vaqtsiz yoki maktab/oila; x3 — bugun bajarilganlar (oxirida)
            for (int n = 0; a != null && n < a.length(); n++) {
                JSONObject x = a.optJSONObject(n);
                if (x == null || !WidgetProvider.in(x, sec) || "a".equals(sec) && x.optInt("d") == 1) continue;
                if ("b".equals(sec) && x.optInt("d") == 1) { if (!pray(d, x)) x3.add(x); continue; }      // o'qilgan namoz tepadagi qatorda turibdi
                ((line ? x.optString("tm").isEmpty() : x.optInt("o") == 1) ? x2 : x1).add(x);
            }
            if (line) {
                Collections.sort(x1, (p, q) -> p.optString("tm").compareTo(q.optString("tm")));
                boolean mark = !"b".equals(sec) || hm.isEmpty();
                for (JSONObject x : x1) {
                    if (!mark && x.optString("tm").compareTo(hm) > 0) { rows.add("!Hozir " + hm); mark = true; }
                    rows.add(x);
                }
                if (!mark && !x1.isEmpty()) rows.add("!Hozir " + hm);
                if (!x2.isEmpty() && !x1.isEmpty()) rows.add("Vaqti belgilanmagan");
            } else if (!x1.isEmpty() && !x2.isEmpty()) rows.add("Maktab");
            if (!line) { rows.addAll(x1); if (!x1.isEmpty() && !x2.isEmpty()) rows.add("Oila"); }
            rows.addAll(x2);
            if (!x3.isEmpty()) { rows.add("Bajarilgan · " + x3.size()); rows.addAll(x3); }
        }
        static boolean pray(JSONObject d, JSONObject x) {
            JSONArray pr = d.optJSONArray("pr");
            for (int n = 0; pr != null && n < pr.length(); n++) if (x.optString("id").equals(pr.optJSONObject(n).optString("id"))) return true;
            return false;
        }
        public int getCount() { return rows.size(); }
        public RemoteViews getLoadingView() { return null; }
        public int getViewTypeCount() { return 4; }
        public long getItemId(int i) { return i; }
        public boolean hasStableIds() { return false; }

        public RemoteViews getViewAt(int i) {
            if (i >= rows.size()) return new RemoteViews(c.getPackageName(), R.layout.grp);
            Object o = rows.get(i);
            if (o instanceof String) {
                boolean now = ((String) o).startsWith("!");
                RemoteViews g = new RemoteViews(c.getPackageName(), now ? R.layout.now : R.layout.grp);
                g.setTextViewText(R.id.g, now ? ((String) o).substring(1) : (String) o);
                return g;
            }
            JSONObject x = (JSONObject) o;
            RemoteViews v = new RemoteViews(c.getPackageName(), line ? R.layout.row_t : R.layout.row);
            String t = x.optString("t"), r = x.optString("r");
            boolean done = x.optInt("d") == 1, late = x.optInt("lt") == 1, now = x.optInt("nw") == 1;
            if (done) {
                SpannableString sp = new SpannableString(t);
                sp.setSpan(new StrikethroughSpan(), 0, t.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                v.setTextViewText(R.id.t, sp);
            } else v.setTextViewText(R.id.t, t);
            v.setTextColor(R.id.t, done ? 0xFF6B7078 : 0xFF1B1D21);
            String s = line && x.has("w") ? x.optString("w") : x.optString("s");
            v.setTextViewText(R.id.s, r.isEmpty() ? s : s + " · " + r);
            v.setTextColor(R.id.s, late ? 0xFFB3261E : 0xFF5F656E);
            if (line) {
                v.setTextViewText(R.id.tm, x.optString("tm"));
                v.setTextColor(R.id.tm, late ? 0xFFB3261E : 0xFF5F656E);
                v.setImageViewResource(R.id.dt, done ? R.drawable.dot_d : late ? R.drawable.dot_l : R.drawable.dot);
                v.setInt(R.id.card, "setBackgroundResource", now ? R.drawable.card_now : R.drawable.card);
            }
            JSONArray b = x.optJSONArray("b");
            int[] all = {R.id.ok, R.id.no, R.id.plus};
            for (int w : all) v.setViewVisibility(w, View.GONE);
            for (int n = 0; b != null && n < b.length(); n++) {
                JSONArray bt = b.optJSONArray(n);
                if (bt == null) continue;
                String op = bt.optString(0), lb = bt.optString(1);
                int w = "no".equals(op) ? R.id.no : lb.startsWith("+") ? R.id.plus : R.id.ok;
                v.setViewVisibility(w, View.VISIBLE);
                if (w == R.id.plus) v.setTextViewText(w, lb);
                if (w == R.id.no) v.setImageViewResource(w, "mt".equals(x.optString("k")) ? R.drawable.i_x : R.drawable.i_back);
                v.setOnClickFillInIntent(w, fill(x, op));
            }
            v.setOnClickFillInIntent(R.id.card, fill(x, "open"));
            v.setViewVisibility(R.id.op, done ? View.GONE : View.VISIBLE);     // hali qilinmagan ish — bir bosishda o'sha joy ochiladi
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
