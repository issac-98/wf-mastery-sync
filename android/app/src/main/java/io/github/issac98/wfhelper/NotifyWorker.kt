package io.github.issac98.wfhelper

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/** 앱을 닫아도 15분쯤마다 커뮤니티·월드·숙제를 확인해서 휴대폰 알림을 띄운다 (푸시 서버 없이). */
class NotifyWorker(ctx: Context, params: WorkerParameters) : Worker(ctx, params) {
    override fun doWork(): Result = try {
        show(applicationContext, Notify.check(applicationContext))
        Result.success()
    } catch (e: Exception) {
        Result.retry()  // 인터넷이 잠깐 끊긴 경우 등
    }

    companion object {
        private const val WORK = "community-notify"
        const val CHANNEL = "community"

        fun start(ctx: Context) {
            val req = PeriodicWorkRequestBuilder<NotifyWorker>(15, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(ctx).enqueueUniquePeriodicWork(WORK, ExistingPeriodicWorkPolicy.KEEP, req)
        }

        fun stop(ctx: Context) {
            WorkManager.getInstance(ctx).cancelUniqueWork(WORK)
        }

        fun channel(ctx: Context) {
            if (Build.VERSION.SDK_INT < 26) return
            val ch = NotificationChannel(CHANNEL, ctx.getString(R.string.channel_name), NotificationManager.IMPORTANCE_DEFAULT)
            ch.description = ctx.getString(R.string.channel_desc)
            ctx.getSystemService(NotificationManager::class.java).createNotificationChannel(ch)
        }

        fun show(ctx: Context, items: List<Notify.Item>) {
            if (items.isEmpty()) return
            if (Build.VERSION.SDK_INT >= 33 &&
                ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
            channel(ctx)
            val nm = NotificationManagerCompat.from(ctx)
            val shown = items.take(5)
            for (it in shown) {
                val title = when (it.kind) {
                    "accepted" -> "답 채택 · ${it.title}"
                    "bug" -> "${if (it.board == "idea") "건의" else "버그 신고"} · ${it.title}"
                    "world", "chores" -> it.title
                    "edited" -> "내 글 수정됨 · ${it.title}"
                    "mention" -> "태그 · ${it.title}"
                    "news" -> "업데이트 소식 · ${it.title}"
                    else -> it.title
                }
                val n = NotificationCompat.Builder(ctx, CHANNEL)
                    .setSmallIcon(R.drawable.ic_stat)
                    .setContentTitle(title)
                    .setContentText(it.text)
                    .setStyle(NotificationCompat.BigTextStyle().bigText(it.text))
                    .setContentIntent(open(ctx, it.postId))
                    .setAutoCancel(true)
                    .setGroup("community")
                    .build()
                nm.notify(it.key.hashCode(), n)
            }
            if (items.size > shown.size) {
                nm.notify(1, NotificationCompat.Builder(ctx, CHANNEL)
                    .setSmallIcon(R.drawable.ic_stat)
                    .setContentTitle("새 알림 ${items.size}개")
                    .setContentText("앱을 열어서 확인해 주세요")
                    .setContentIntent(open(ctx, null))
                    .setGroup("community").setGroupSummary(true).setAutoCancel(true)
                    .build())
            }
        }

        private fun open(ctx: Context, postId: String?): PendingIntent {
            val i = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            if (postId != null) i.putExtra(MainActivity.EXTRA_POST, postId)
            return PendingIntent.getActivity(ctx, (postId ?: "").hashCode(), i, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        }
    }
}
