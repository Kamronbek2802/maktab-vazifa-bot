package uz.yuksalish.vidjet;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.widget.RemoteViews;
import org.json.JSONArray;
import org.json.JSONObject;

public class WidgetProvider extends AppWidgetProvider {
    static final String REFRESH = "uz.yuksalish.vidjet.REFRESH", AUTO = "uz.yuksalish.vidjet.AUTO", TAB = "uz.yuksalish.vidjet.TAB";
    /** Chap ustun: k — kecha bajarilgan, b — bugun, e — ertaga, z — zarur, m — majlis va tadbirlar, a — hammasi. k/b/e — vaqt chizig'ida. */
    static final String[] SEC = {"k", "b", "e", "z", "m", "a"}, NAME = {"Keça", "Bugun", "Ertaga", "Zarur", "Majlis", "Hammasi"};
    static final String[] EMPTY = {"Keça bajarilgan iş yöq", "Bugunga iş yöq", "Ertaga uçun hozirça iş yöq", "Zarur iş yöq, hammasi joyida", "Yaqin 2 haftada majlis yoki tadbir yöq", "Oçiq vazifa yöq"};

    @Override
    public void onReceive(Context c, Intent i) {
        super.onReceive(c, i);
        String a = i.getAction();
        if (TAB.equals(a)) {
            int id = i.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, 0);
            Api.p(c).edit().putString("sec_" + id, i.getStringExtra("sec")).apply();
            AppWidgetManager m = AppWidgetManager.getInstance(c);
            draw(c, m, new int[]{id});
            m.notifyAppWidgetViewDataChanged(id, R.id.list);
            return;
        }
        if (REFRESH.equals(a) || AUTO.equals(a) || AppWidgetManager.ACTION_APPWIDGET_UPDATE.equals(a)) {
            if (REFRESH.equals(a)) { Api.p(c).edit().putBoolean("busy", true).apply(); updateAll(c); }
            final Context app = c.getApplicationContext();
            final PendingResult r = goAsync();
            new Thread(() -> { try { Api.refresh(app); } finally { r.finish(); } }).start();
        }
    }

    @Override
    public void onUpdate(Context c, AppWidgetManager m, int[] ids) {
        draw(c, m, ids);
        RefreshJob.schedule(c);
        Alarm.schedule(c);
    }

    @Override
    public void onDisabled(Context c) { Alarm.cancel(c); }

    static void updateAll(Context c) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        int[] ids = m.getAppWidgetIds(new ComponentName(c, WidgetProvider.class));
        if (ids.length == 0) return;
        draw(c, m, ids);
        m.notifyAppWidgetViewDataChanged(ids, R.id.list);
    }

    static int mut() { return Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0; }

    static boolean in(JSONObject x, String sec) { return x.optString("sec", "za").contains(sec); }

    static String tab(Context c, int id) { return Api.p(c).getString("sec_" + id, "b"); }

    @Override
    public void onAppWidgetOptionsChanged(Context c, AppWidgetManager m, int id, Bundle o) { draw(c, m, new int[]{id}); }

    static void draw(Context c, AppWidgetManager m, int[] ids) {
        JSONObject d = Api.data(c);
        JSONArray items = d.optJSONArray("items"), pr = d.optJSONArray("pr"), st = d.optJSONArray("st");
        int[] cnt = new int[SEC.length];
        for (int n = 0; items != null && n < items.length(); n++) {
            JSONObject x = items.optJSONObject(n);
            if (x != null) for (int s = 0; s < SEC.length; s++) if (in(x, SEC[s]) && (s == 0 || x.optInt("d") == 0)) cnt[s]++;
        }
        boolean noKey = Api.key(c).isEmpty(), busy = Api.p(c).getBoolean("busy", false);
        String err = Api.p(c).getString("err", ""), hd = d.optString("hd");
        int done = st == null ? 0 : st.optInt(0), all = st == null ? 0 : st.optInt(1), pct = all == 0 ? 0 : Math.round(done * 100f / all);
        String title = noKey ? "Yuksalish" : st == null ? "Yuksalish" : all == 0 ? "Bugunga iş yöq" : done >= all ? "Hammasi bajarildi" : done + "/" + all + " iş bajarildi";
        String sub = busy ? "Yangilanmoqda…" : !err.isEmpty() ? err : !hd.isEmpty() ? hd + " · " + d.optString("at") + " da yangilandi"
                : d.has("at") ? d.optString("dt") + " · " + d.optString("at") + " da yangilandi" : "Yuklanmoqda…";
        for (int id : ids) {
            String cur = tab(c, id);
            int h = m.getAppWidgetOptions(id).getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 400);
            RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget);
            Intent svc = new Intent(c, ListService.class).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id);
            svc.setData(Uri.parse(svc.toUri(Intent.URI_INTENT_SCHEME)));
            v.setRemoteAdapter(R.id.list, svc);
            v.setEmptyView(R.id.list, R.id.empty);
            v.setTextViewText(R.id.title, title);
            v.setTextViewText(R.id.sub, sub);
            v.setTextColor(R.id.sub, err.isEmpty() || busy ? 0xFF6B7078 : 0xFFB3261E);
            v.setViewVisibility(R.id.stat, all > 0 ? View.VISIBLE : View.GONE);
            v.setProgressBar(R.id.ring, 100, pct, false);
            v.setTextViewText(R.id.pct, pct + "%");
            // 🕌 namozlar qatori (oila botiga ulangan bo'lsa; past vidjetda yashiriladi)
            v.removeAllViews(R.id.pr);
            boolean showPr = pr != null && pr.length() > 0 && h >= 260;
            v.setViewVisibility(R.id.pr, showPr ? View.VISIBLE : View.GONE);
            for (int n = 0; showPr && n < pr.length(); n++) {
                JSONObject x = pr.optJSONObject(n);
                if (x == null) continue;
                boolean ok = x.optInt("d") == 1, can = x.optInt("c") == 1, now = x.optInt("nw") == 1;
                RemoteViews p = new RemoteViews(c.getPackageName(), R.layout.prayer);
                p.setInt(R.id.pc, "setBackgroundResource", ok ? R.drawable.c_done : now ? R.drawable.c_acc : can ? R.drawable.c_late : R.drawable.c_line);
                p.setViewVisibility(R.id.pi, ok ? View.VISIBLE : View.GONE);
                if (ok) p.setImageViewResource(R.id.pi, R.drawable.i_check_o);
                p.setTextViewText(R.id.pt, ok ? "" : x.optString("tm"));
                p.setTextColor(R.id.pt, now ? 0xFFFFFFFF : can ? 0xFFB3261E : 0xFF4A505A);
                p.setTextViewText(R.id.pn, x.optString("n"));
                p.setTextColor(R.id.pn, now ? 0xFFC24E00 : 0xFF4A505A);
                p.setContentDescription(R.id.p, x.optString("n") + (ok ? ", öqildi" : can ? ", öqidim deb belgilaş" : ", " + x.optString("tm") + " da kiradi"));
                Intent a = new Intent(c, ActionActivity.class).putExtra("op", can && !ok ? "ok" : "open").putExtra("k", "fx").putExtra("id", x.optString("id"))
                        .putExtra("t", x.optString("n")).putExtra("go", "today").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                p.setOnClickPendingIntent(R.id.p, PendingIntent.getActivity(c, 50 + n, a, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
                v.addView(R.id.pr, p);
            }
            // chap ustun: bo'limlar va soni
            v.removeAllViews(R.id.rail);
            int ci = 1;
            for (int s = 0; s < SEC.length; s++) {
                boolean on = SEC[s].equals(cur);
                if (on) ci = s;
                RemoteViews r = new RemoteViews(c.getPackageName(), R.layout.rail);
                r.setTextViewText(R.id.rc, String.valueOf(cnt[s]));
                r.setTextViewText(R.id.rn, NAME[s]);
                r.setInt(R.id.r0, "setBackgroundResource", on ? R.drawable.rail_on : 0);
                r.setTextColor(R.id.rc, on ? 0xFFFFFFFF : s == 3 && cnt[s] > 0 ? 0xFFB3261E : 0xFF1B1D21);
                r.setTextColor(R.id.rn, on ? 0xFFFFFFFF : 0xFF4A505A);
                Intent t = new Intent(c, WidgetProvider.class).setAction(TAB).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id).putExtra("sec", SEC[s]);
                r.setOnClickPendingIntent(R.id.r0, PendingIntent.getBroadcast(c, 100 + id * 10 + s, t, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
                v.addView(R.id.rail, r);
            }
            v.setTextViewText(R.id.empty, noKey ? "Ilovani oçib, botdagi /vidjet kalitini kiriting" : !err.isEmpty() && !d.has("items") ? err : EMPTY[ci]);
            PendingIntent ref = PendingIntent.getBroadcast(c, 0, new Intent(c, WidgetProvider.class).setAction(REFRESH),
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            v.setOnClickPendingIntent(R.id.refresh, ref);
            PendingIntent main = PendingIntent.getActivity(c, 2, new Intent(c, MainActivity.class),
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            v.setOnClickPendingIntent(R.id.head, main);
            v.setOnClickPendingIntent(R.id.empty, noKey ? main : ref);
            PendingIntent tpl = PendingIntent.getActivity(c, 1, new Intent(c, ActionActivity.class), PendingIntent.FLAG_UPDATE_CURRENT | mut());
            v.setPendingIntentTemplate(R.id.list, tpl);
            m.updateAppWidget(id, v);
        }
    }
}
