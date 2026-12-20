package uz.yuksalish.vidjet;

import android.app.Activity;
import android.appwidget.AppWidgetManager;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ComponentName;
import android.os.Bundle;
import android.text.InputType;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import org.json.JSONArray;
import org.json.JSONObject;

/** Sozlash: kalitni kiritish, ulanishni tekshirish, vidjetni ekranga qo'shish. */
public class MainActivity extends Activity {
    EditText key, url;
    TextView status;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setStatusBarColor(Ui.ORANGE);
        int pad = Ui.dp(this, 20);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(pad, pad, pad, pad);
        box.setBackgroundColor(0xFFFFFBF6);

        box.addView(Ui.text(this, "📲 Yuksalish vidjet", 24, Ui.INK, true));
        box.addView(Ui.text(this, "Telefon ekranida topşiriqlar, oila vazifalari, majlis va tadbirlar turadi: ⚡ zarur, bugungi, ertangi va keçagi işlar. Tasdiqlaş, qaytariş, «Bajardim» — Telegram'ni oçmasdan. Har 5 daqiqada özi yangilanadi.", 15, Ui.MUTED, false), Ui.lp(this, 6));

        box.addView(Ui.text(this, "1. Botga /vidjet deb yozing — kalit keladi.\n2. Kalitni bosib nusxa oling va şu yerga qöying.\n3. «Ulaş», keyin «Vidjetni ekranga qöşiş».", 15, Ui.INK, false), Ui.lp(this, 18));

        key = new EditText(this);
        key.setHint("YV1.…  (botdagi kalit)");
        key.setSingleLine(true);
        key.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        key.setBackground(Ui.field(this));
        key.setPadding(Ui.dp(this, 14), Ui.dp(this, 12), Ui.dp(this, 14), Ui.dp(this, 12));
        key.setText(Api.key(this));
        box.addView(key, Ui.lp(this, 14));

        Button go = Ui.button(this, "🔗 Ulaş", Ui.ORANGE, 0xFFFFFFFF, 0);
        go.setOnClickListener(v -> connect());
        box.addView(go, Ui.lp(this, 10));

        status = Ui.text(this, "", 15, Ui.MUTED, false);
        box.addView(status, Ui.lp(this, 10));

        Button pin = Ui.button(this, "📌 Vidjetni ekranga qöşiş", Ui.GREEN, 0xFFFFFFFF, 0);
        pin.setOnClickListener(v -> pin());
        box.addView(pin, Ui.lp(this, 14));
        box.addView(Ui.text(this, "Agar tugma işlamasa: bosh ekranning böş joyini bosib turing → «Vidjetlar» → «Yuksalish vidjet».", 13, Ui.MUTED, false), Ui.lp(this, 6));

        box.addView(Ui.text(this, "Server manzili", 13, Ui.MUTED, true), Ui.lp(this, 28));
        url = new EditText(this);
        url.setSingleLine(true);
        url.setTextSize(13);
        url.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        url.setBackground(Ui.field(this));
        url.setPadding(Ui.dp(this, 12), Ui.dp(this, 8), Ui.dp(this, 12), Ui.dp(this, 8));
        url.setText(Api.url(this));
        box.addView(url, Ui.lp(this, 4));

        Button off = Ui.button(this, "Kalitni öçiriş", 0xFFFFFFFF, Ui.RED, Ui.RED);
        off.setOnClickListener(v -> {
            Api.p(this).edit().remove("key").remove("data").remove("err").apply();
            key.setText("");
            status.setText("Kalit öçirildi. Botda ham /vidjet_ochir yozing.");
            WidgetProvider.updateAll(this);
        });
        box.addView(off, Ui.lp(this, 20));

        ScrollView sv = new ScrollView(this);
        sv.addView(box);
        setContentView(sv);
        showState();
    }

    void showState() {
        JSONObject d = Api.data(this);
        JSONArray a = d.optJSONArray("items");
        String err = Api.p(this).getString("err", "");
        if (Api.key(this).isEmpty()) status.setText("Hali ulanmagan.");
        else if (!err.isEmpty()) status.setText("⚠️ " + err);
        else if (a != null) status.setText("✅ Ulangan" + (d.optString("me").isEmpty() ? "" : ": " + d.optString("me")) + " · " + a.length() + " ta · " + d.optString("at"));
    }

    @Override
    public void onWindowFocusChanged(boolean has) {
        super.onWindowFocusChanged(has);
        if (!has || !key.getText().toString().trim().isEmpty()) return;
        try {                                   // botdan nusxa olingan kalit — o'zi qo'yiladi
            ClipboardManager cm = getSystemService(ClipboardManager.class);
            ClipData cd = cm == null ? null : cm.getPrimaryClip();
            CharSequence s = cd != null && cd.getItemCount() > 0 ? cd.getItemAt(0).getText() : null;
            if (s != null && s.toString().trim().matches("YV1\\.[A-Za-z0-9_-]{20,}")) {
                key.setText(s.toString().trim());
                status.setText("📋 Kalit nusxadan olindi — «Ulaş» ni bosing.");
            }
        } catch (Exception ignored) { }
    }

    void connect() {
        String k = key.getText().toString().trim(), u = url.getText().toString().trim();
        if (!k.matches("YV1\\.[A-Za-z0-9_-]{20,}")) { status.setText("⚠️ Kalit «YV1.» bilan boşlanadi. Botda /vidjet yozib oling."); return; }
        Api.p(this).edit().putString("key", k).putString("url", u.isEmpty() ? Api.DEF_URL : u).apply();
        status.setText("⏳ Tekşirilmoqda…");
        new Thread(() -> {
            String msg;
            try {
                JSONObject j = Api.call(this, null);
                Api.store(this, j);
                JSONArray a = j.optJSONArray("items");
                msg = "✅ Ulandi" + (j.optString("me").isEmpty() ? "" : ": " + j.optString("me")) + " · hozir " + (a == null ? 0 : a.length()) + " ta";
                RefreshJob.schedule(this);
                Alarm.schedule(this);
            } catch (Exception e) {
                Api.fail(this, e.getMessage());
                msg = "❌ " + e.getMessage();
            }
            final String m = msg;
            runOnUiThread(() -> status.setText(m));
        }).start();
    }

    void pin() {
        AppWidgetManager m = getSystemService(AppWidgetManager.class);
        if (m != null && m.isRequestPinAppWidgetSupported()) m.requestPinAppWidget(new ComponentName(this, WidgetProvider.class), null, null);
        else Toast.makeText(this, "Bosh ekranni bosib turing → Vidjetlar → Yuksalish vidjet", Toast.LENGTH_LONG).show();
    }
}
