package uz.yuksalish.vidjet;

import android.content.Context;
import android.content.SharedPreferences;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import org.json.JSONException;
import org.json.JSONObject;

/** Server bilan aloqa: botdagi /vidjet bergan kalit X-Vidjet sarlavhasida yuboriladi. */
final class Api {
    static final String DEF_URL = "https://api.yuksalish-maktablari.uz/kundalik_vazifalar";

    static SharedPreferences p(Context c) { return c.getSharedPreferences("v", Context.MODE_PRIVATE); }
    static String url(Context c) { return p(c).getString("url", DEF_URL); }
    static String key(Context c) { return p(c).getString("key", ""); }

    static JSONObject call(Context c, JSONObject body) throws Exception {
        HttpURLConnection h = (HttpURLConnection) new URL(url(c).replaceAll("/+$", "") + "/vapi/w").openConnection();
        h.setConnectTimeout(15000);
        h.setReadTimeout(25000);
        h.setRequestMethod(body == null ? "GET" : "POST");
        h.setRequestProperty("X-Vidjet", key(c));
        h.setRequestProperty("Accept", "application/json");
        h.setRequestProperty("User-Agent", "YuksalishVidjet/4");
        h.setRequestProperty("X-Vidjet-V", "4");
        if (body != null) {
            h.setDoOutput(true);
            h.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            try (OutputStream o = h.getOutputStream()) { o.write(body.toString().getBytes(StandardCharsets.UTF_8)); }
        }
        int code;
        String s;
        try {
            code = h.getResponseCode();
            InputStream in = code >= 400 ? h.getErrorStream() : h.getInputStream();
            s = read(in);
        } catch (IOException e) {
            throw new Exception("Internet yöq yoki server javob bermayapti");
        } finally {
            h.disconnect();
        }
        JSONObject j;
        try { j = new JSONObject(s); } catch (JSONException e) { throw new Exception(code == 404 ? "Serverda vidjet hali yöq (404)" : "Server javob bermayapti (" + code + ")"); }
        if (code >= 400) throw new Exception(j.optString("error", code == 404 ? "Serverda vidjet hali yöq (404)" : "Xato " + code));
        return j;
    }

    static String read(InputStream in) throws IOException {
        if (in == null) return "";
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        for (int n; (n = in.read(buf)) > 0; ) b.write(buf, 0, n);
        in.close();
        return b.toString("UTF-8");
    }

    static JSONObject data(Context c) {
        try { return new JSONObject(p(c).getString("data", "{}")); } catch (JSONException e) { return new JSONObject(); }
    }

    /** Javobni saqlaydi (POST javobida faqat items va at bor — qolgani eskisidan) va vidjetlarni yangilaydi. */
    static void store(Context c, JSONObject j) {
        JSONObject d = data(c);
        try {
            for (java.util.Iterator<String> it = j.keys(); it.hasNext(); ) { String k = it.next(); d.put(k, j.get(k)); }
        } catch (JSONException ignored) { }
        p(c).edit().putString("data", d.toString()).putString("err", "").putBoolean("busy", false).apply();
        WidgetProvider.updateAll(c);
    }

    static void fail(Context c, String e) {
        p(c).edit().putString("err", e).putBoolean("busy", false).apply();
        WidgetProvider.updateAll(c);
    }

    static void refresh(Context c) {
        if (key(c).isEmpty()) { fail(c, "Ilovani oçib, botdagi kalitni kiriting"); return; }
        try { store(c, call(c, null)); } catch (Exception e) { fail(c, e.getMessage()); }
    }
}
