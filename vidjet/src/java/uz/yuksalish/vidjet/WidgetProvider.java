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
    static final String REFRESH = "uz.yuksalish.vidjet.REFRESH";

    @Override
    public void onReceive(Context c, Intent i) {
        super.onReceive(c, i);
        String a = i.getAction();
        if (REFRESH.equals(a) || AppWidgetManager.ACTION_APPWIDGET_UPDATE.equals(a)) {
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
    }

    static void updateAll(Context c) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        int[] ids = m.getAppWidgetIds(new ComponentName(c, WidgetProvider.class));
        if (ids.length == 0) return;
        draw(c, m, ids);
        m.notifyAppWidgetViewDataChanged(ids, R.id.list);
    }

    static int mut() { return Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0; }

    static void draw(Context c, AppWidgetManager m, int[] ids) {
        JSONObject d = Api.data(c);
        JSONArray items = d.optJSONArray("items");
        int n = items == null ? 0 : items.length();
        boolean noKey = Api.key(c).isEmpty();
        String err = Api.p(c).getString("err", "");
        boolean busy = Api.p(c).getBoolean("busy", false);
        String title = n > 0 ? "Yuksalish · " + n + " ta kutmoqda" : "Yuksalish · topşiriqlar";
        String sub = busy ? "Yangilanmoqda…" : !err.isEmpty() ? "⚠️ " + err : d.has("at") ? "Yangilandi: " + d.optString("at") : "Yuklanmoqda…";
        for (int id : ids) {
            RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget);
            Intent svc = new Intent(c, ListService.class).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id);
            svc.setData(Uri.parse(svc.toUri(Intent.URI_INTENT_SCHEME)));
            v.setRemoteAdapter(R.id.list, svc);
            v.setEmptyView(R.id.list, R.id.empty);
            v.setTextViewText(R.id.title, title);
            v.setTextViewText(R.id.sub, sub);
            v.setTextViewText(R.id.empty, noKey ? "Ilovani oçib, botdagi /vidjet kalitini kiriting" : !err.isEmpty() && !d.has("items") ? "⚠️ " + err : "Hozirça topşiriq yöq ✨");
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
