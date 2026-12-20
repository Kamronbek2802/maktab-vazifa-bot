package uz.yuksalish.vidjet;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import org.json.JSONArray;
import org.json.JSONObject;

/** Vidjetdagi tugma: ✅ — darhol yuboradi; ↩️ — sabab so'raydi; qatorni bosish — Telegram'da o'sha joy ochiladi. */
public class ActionActivity extends Activity {
    LinearLayout box;
    TextView info;
    String k, id, title, q;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Intent i = getIntent();
        String op = i.getStringExtra("op");
        k = i.getStringExtra("k");
        id = i.getStringExtra("id");
        title = i.getStringExtra("t");
        q = i.getStringExtra("q");
        if ("open".equals(op)) { open(i.getStringExtra("go")); return; }
        int pad = Ui.dp(this, 20);
        box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(pad, pad, pad, Ui.dp(this, 14));
        box.setMinimumWidth(Ui.dp(this, 300));
        setContentView(box);
        setFinishOnTouchOutside(true);
        if ("no".equals(op)) askWhy();
        else { head("✅ " + ("rev".equals(k) ? "Tasdiqlanmoqda" : "Yuborilmoqda") + "…"); send("ok", ""); }
    }

    void head(String h) {
        box.removeAllViews();
        box.addView(Ui.text(this, h, 19, Ui.INK, true));
        box.addView(Ui.text(this, title == null ? "" : "📌 " + title, 14, Ui.MUTED, false), Ui.lp(this, 6));
        info = Ui.text(this, "", 14, Ui.RED, false);
        box.addView(info, Ui.lp(this, 8));
    }

    void askWhy() {
        boolean mt = "mt".equals(k);
        head(mt ? "❌ Nega bora olmaysiz?" : "↩️ Nega qaytarilmoqda?");
        JSONArray why = null;
        try { if (q != null && !q.isEmpty()) why = new JSONArray(q); } catch (Exception ignored) { }
        if (why == null || why.length() == 0) why = Api.data(this).optJSONArray("why");
        if (why == null) why = new JSONArray();
        for (int n = 0; n < why.length(); n++) {
            final String w = why.optString(n);
            Button b = Ui.button(this, w, 0xFFFFFFFF, Ui.INK, 0xFFD9DCE1);
            b.setOnClickListener(v -> send("no", w));
            box.addView(b, Ui.lp(this, 8));
        }
        final EditText e = new EditText(this);
        e.setHint("Yoki öz sababingizni yozing…");
        e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        e.setMaxLines(4);
        e.setBackground(Ui.field(this));
        e.setPadding(Ui.dp(this, 12), Ui.dp(this, 10), Ui.dp(this, 12), Ui.dp(this, 10));
        box.addView(e, Ui.lp(this, 12));
        Button s = Ui.button(this, mt ? "❌ Bora olmayman" : "↩️ Qaytariş", Ui.RED, 0xFFFFFFFF, 0);
        s.setOnClickListener(v -> {
            String t = e.getText().toString().trim();
            if (t.length() < 3) { info.setText("Sababni yozing (kamida 3 harf)."); return; }
            send("no", t);
        });
        box.addView(s, Ui.lp(this, 8));
        Button c = Ui.button(this, "Bekor qiliş", 0x00000000, Ui.MUTED, 0);
        c.setOnClickListener(v -> finish());
        box.addView(c, Ui.lp(this, 4));
    }

    void send(String a, String note) {
        if ("no".equals(a)) head("mt".equals(k) ? "❌ Yuborilmoqda…" : "↩️ Qaytarilmoqda…");
        info.setTextColor(Ui.MUTED);
        info.setText("⏳ Serverga yuborilmoqda…");
        new Thread(() -> {
            String ok = null, err = null;
            try {
                JSONObject body = new JSONObject().put("k", k).put("id", id).put("a", a).put("note", note);
                JSONObject j = Api.call(this, body);
                ok = j.optString("msg", "✅ Tayyor");
                Api.store(this, j);
            } catch (Exception e) {
                err = e.getMessage();
                Api.refresh(getApplicationContext());           // eskirgan bo'lsa — ro'yxat yangilansin
            }
            final String fOk = ok, fErr = err;
            runOnUiThread(() -> {
                if (fOk != null) {
                    Toast.makeText(this, fOk, Toast.LENGTH_SHORT).show();
                    finish();
                } else {
                    info.setTextColor(Ui.RED);
                    info.setText("❌ " + fErr);
                    new Handler(Looper.getMainLooper()).postDelayed(this::finish, 3500);
                }
            });
        }).start();
    }

    void open(String go) {
        JSONObject d = Api.data(this);
        String bot = k != null && k.startsWith("f") ? d.optString("fbot") : d.optString("bot");
        try {
            if (bot.isEmpty()) throw new Exception();
            Intent v = new Intent(Intent.ACTION_VIEW, Uri.parse(bot + (go == null || go.isEmpty() ? "?startapp" : "?startapp=" + go)));
            v.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(v);
        } catch (Exception e) {
            Toast.makeText(this, "Telegram topilmadi", Toast.LENGTH_SHORT).show();
        }
        finish();
    }
}
