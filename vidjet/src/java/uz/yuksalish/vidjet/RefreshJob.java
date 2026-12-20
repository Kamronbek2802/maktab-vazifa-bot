package uz.yuksalish.vidjet;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;

/** Har 15 daqiqada (internet bo'lsa) vidjetni yangilaydi. */
public class RefreshJob extends JobService {
    static void schedule(Context c) {
        try {
            JobScheduler js = c.getSystemService(JobScheduler.class);
            if (js == null || js.getPendingJob(1) != null) return;
            js.schedule(new JobInfo.Builder(1, new ComponentName(c, RefreshJob.class))
                .setPeriodic(15 * 60 * 1000L).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build());
        } catch (RuntimeException ignored) { }    // fon yangilashi bo'lmasa ham vidjet ⟳ bilan ishlaydi
    }

    @Override
    public boolean onStartJob(JobParameters p) {
        Alarm.schedule(getApplicationContext());               // 5 daqiqalik yangilash yo'qolgan bo'lsa — qayta qo'yiladi
        new Thread(() -> { Api.refresh(getApplicationContext()); jobFinished(p, false); }).start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters p) { return true; }
}
