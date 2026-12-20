package uz.yuksalish.vidjet;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.widget.RemoteViews;
import org.json.JSONArray;
import org.json.JSONObject;

public class WidgetProvider extends AppWidgetProvider {
    static final String REFRESH = "uz.yuksalish.vidjet.REFRESH", AUTO = "uz.yuksalish.vidjet.AUTO", TAB = "uz.yuksalish.vidjet.TAB";
    /** Bo'limlar: z ⚡ zarur, b ☀️ bugun, e ➡️ ertaga, k ✓ kecha bajarilgan, m 🗓 majlis va tadbirlar, a 📋 hammasi. */
    static final String[] SEC = {"z", "b", "e", "k", "m", "a"}, ICON = {"⚡", "☀️", "➡️", "✓", "🗓", "📋"}, NAME = {"Zarur", "Bugun", "Ertaga", "Keça", "Majlis", "Hammasi"};
    static final int[] TABS = {R.id.tab0, R.id.tab1, R.id.tab2, R.id.tab3, R.id.tab4, R.id.tab5};
    static final String[] EMPTY = {"Zarur iş yöq — hammasi joyida ✨", "Bugunga hec narsa yöq ✨", "Ertaga uçun hec narsa yöq", "Keça bajarilgan iş yöq", "Yaqin 2 haftada majlis yoki tadbir yöq", "Hozirça vazifa yöq ✨"};

    @Override
    public void onReceive(Context c, Intent i) {
        super.onReceive(c, i);
        String a = i.getAction();
        if (TAB.equals(a)) {
            int id = i.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, 0);
            Api.p(c).edit().putString("tab_" + id, i.getStringExtra("sec")).apply();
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

    /** Yozuv shu bo'limdami. Eski server (sec yo'q) — hammasi zarur va hammasi bo'limida. */
    static boolean in(JSONObject x, String sec) { return x.optString("sec", "za").contains(sec); }

    static String tab(Context c, int id) { return Api.p(c).getString("tab_" + id, "z"); }

    static void draw(Context c, AppWidgetManager m, int[] ids) {
        JSONObject d = Api.data(c);
        JSONArray items = d.optJSONArray("items");
        int[] cnt = new int[SEC.length];
        for (int n = 0; items != null && n < items.length(); n++) {
            JSONObject x = items.optJSONObject(n);
            if (x != null) for (int s = 0; s < SEC.length; s++) if (in(x, SEC[s])) cnt[s]++;
        }
        boolean noKey = Api.key(c).isEmpty();
        String err = Api.p(c).getString("err", "");
        boolean busy = Api.p(c).getBoolean("busy", false);
        String sub = busy ? "yangilanmoqda…" : !err.isEmpty() ? "⚠️ " + err : d.has("at") ? "⟳ " + d.optString("at") : "yuklanmoqda…";
        for (int id : ids) {
            String cur = tab(c, id);
            RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget);
            Intent svc = new Intent(c, ListService.class).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id);
            svc.setData(Uri.parse(svc.toUri(Intent.URI_INTENT_SCHEME)));
            v.setRemoteAdapter(R.id.list, svc);
            v.setEmptyView(R.id.list, R.id.empty);
            v.setTextViewText(R.id.title, "Yuksalish");
            v.setTextViewText(R.id.sub, sub);
            int ci = 0;
            for (int s = 0; s < SEC.length; s++) {
                boolean on = SEC[s].equals(cur);
                if (on) ci = s;
                v.setTextViewText(TABS[s], ICON[s] + " " + cnt[s] + "\n" + NAME[s]);
                v.setInt(TABS[s], "setBackgroundResource", on ? R.drawable.tab_on : R.drawable.tab_off);
                v.setTextColor(TABS[s], on ? 0xFFE2621B : 0xFFFFFFFF);
                Intent t = new Intent(c, WidgetProvider.class).setAction(TAB).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id).putExtra("sec", SEC[s]);
                v.setOnClickPendingIntent(TABS[s], PendingIntent.getBroadcast(c, 100 + id * 10 + s, t, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
            }
            v.setTextViewText(R.id.empty, noKey ? "Ilovani oçib, botdagi /vidjet kalitini kiriting" : !err.isEmpty() && !d.has("items") ? "⚠️ " + err : EMPTY[ci]);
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
