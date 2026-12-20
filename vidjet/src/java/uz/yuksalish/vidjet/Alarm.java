package uz.yuksalish.vidjet;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;

/** Har 5 daqiqada vidjetni yangilaydi (telefon uxlab yotganda uyg'otmaydi — ekran yonganda darhol yangilanadi). */
final class Alarm {
    static final long EVERY = 5 * 60 * 1000L;

    static PendingIntent pi(Context c) {
        return PendingIntent.getBroadcast(c, 7, new Intent(c, WidgetProvider.class).setAction(WidgetProvider.AUTO),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static void schedule(Context c) {
        try {
            AlarmManager am = c.getSystemService(AlarmManager.class);
            if (am != null) am.setRepeating(AlarmManager.RTC, System.currentTimeMillis() + EVERY, EVERY, pi(c));
        } catch (RuntimeException ignored) { }
    }

    static void cancel(Context c) {
        try {
            AlarmManager am = c.getSystemService(AlarmManager.class);
            if (am != null) am.cancel(pi(c));
        } catch (RuntimeException ignored) { }
    }
}
