package uz.yuksalish.vidjet;

import android.content.Context;
import android.content.Intent;
import android.view.View;
import android.widget.RemoteViews;
import android.widget.RemoteViewsService;
import org.json.JSONArray;
import org.json.JSONObject;

public class ListService extends RemoteViewsService {
    @Override
    public RemoteViewsFactory onGetViewFactory(Intent intent) { return new F(getApplicationContext()); }

    static class F implements RemoteViewsFactory {
        final Context c;
        JSONArray a = new JSONArray();

        F(Context c) { this.c = c; }

        public void onCreate() { }
        public void onDestroy() { }
        public void onDataSetChanged() {
            JSONArray x = Api.data(c).optJSONArray("items");
            a = x == null ? new JSONArray() : x;
        }
        public int getCount() { return a.length(); }
        public RemoteViews getLoadingView() { return null; }
        public int getViewTypeCount() { return 1; }
        public long getItemId(int i) { return i; }
        public boolean hasStableIds() { return false; }

        public RemoteViews getViewAt(int i) {
            RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.row);
            JSONObject x = a.optJSONObject(i);
            if (x == null) return v;
            String k = x.optString("k"), r = x.optString("r");
            v.setTextViewText(R.id.t, x.optString("t"));
            v.setTextViewText(R.id.s, x.optString("s"));
            v.setTextViewText(R.id.r, r.isEmpty() ? "" : "💬 " + r);
            v.setViewVisibility(R.id.r, r.isEmpty() ? View.GONE : View.VISIBLE);
            boolean rev = "rev".equals(k);
            v.setTextViewText(R.id.ok, rev ? "✅ Tasdiqlaş" : "do".equals(k) ? "✅ Bajardim" : "✅ Bajarildi");
            v.setViewVisibility(R.id.no, rev ? View.VISIBLE : View.GONE);
            v.setOnClickFillInIntent(R.id.ok, fill(x, "ok"));
            v.setOnClickFillInIntent(R.id.no, fill(x, "no"));
            v.setOnClickFillInIntent(R.id.card, fill(x, "open"));
            return v;
        }

        static Intent fill(JSONObject x, String op) {
            return new Intent().putExtra("op", op).putExtra("k", x.optString("k")).putExtra("id", x.optString("id"))
                    .putExtra("t", x.optString("t")).putExtra("go", x.optString("go"));
        }
    }
}
