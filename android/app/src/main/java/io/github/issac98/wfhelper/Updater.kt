package io.github.issac98.wfhelper

import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * 새 APK: GitHub 최신 릴리스에 붙은 wf-helper-android-<버전>.apk 가 지금 버전보다 높으면 [설치]를 띄운다 (6시간에 한 번 확인).
 * [설치] → 앱 안에서 받기(우리 저장소 릴리스 주소만, 크기 확인) → 안드로이드 설치 화면. 설치 버튼은 사용자가 누른다
 * (안드로이드가 완전 자동 설치를 막음). 처음 한 번은 '이 앱에서 설치 허용'을 켜야 해서 설정 화면으로 보내고, 돌아오면 이어서.
 * 같은 서명 키로 만든 APK만 덮어 설치된다 (안드로이드가 확인). 받은 파일은 앱 캐시 apk/ 에 두고 다음 받기 때 지움.
 */
object Updater {
    private const val API = "https://api.github.com/repos/issac-98/wf-mastery-sync/releases/latest"
    private const val DL = "https://github.com/issac-98/wf-mastery-sync/releases/download/"
    private val APK = Regex("^wf-helper-android-(\\d+(?:\\.\\d+)*)\\.apk$")
    private var pending: File? = null   // 설치 허용을 켜러 간 사이 기다리는 파일

    fun newer(a: String, b: String): Boolean {
        val x = a.split(".").map { it.toIntOrNull() ?: 0 }
        val y = b.split(".").map { it.toIntOrNull() ?: 0 }
        for (i in 0 until maxOf(x.size, y.size)) {
            val d = x.getOrElse(i) { 0 } - y.getOrElse(i) { 0 }
            if (d != 0) return d > 0
        }
        return false
    }

    fun check(act: Activity) {
        val p = act.getSharedPreferences("wfm.app", Context.MODE_PRIVATE)
        if (System.currentTimeMillis() - p.getLong("updateAt", 0) < 6 * 3600000L) return
        Thread {
            try {
                val rel = JSONObject(Net.get(API, mapOf("Accept" to "application/vnd.github+json")))
                p.edit().putLong("updateAt", System.currentTimeMillis()).apply()
                val assets = rel.optJSONArray("assets") ?: return@Thread
                for (i in 0 until assets.length()) {
                    val a = assets.getJSONObject(i)
                    val name = a.optString("name")
                    val v = APK.find(name)?.groupValues?.get(1) ?: continue
                    if (!newer(v, BuildConfig.VERSION_NAME)) return@Thread
                    val url = a.optString("browser_download_url")
                    if (!url.startsWith(DL)) return@Thread  // 우리 저장소 릴리스 파일만
                    val size = a.optLong("size")
                    act.runOnUiThread {
                        if (act.isFinishing) return@runOnUiThread
                        AlertDialog.Builder(act)
                            .setTitle("새 버전이 있습니다")
                            .setMessage("WF 도우미 앱 $v 이 나왔습니다 (지금 ${BuildConfig.VERSION_NAME}).\n[설치]를 누르면 받아서 설치 화면을 엽니다.")
                            .setPositiveButton("설치") { _, _ -> download(act, url, name, size) }
                            .setNegativeButton("나중에", null)
                            .show()
                    }
                    return@Thread
                }
            } catch (e: Exception) { /* 다음에 다시 */ }
        }.start()
    }

    private fun download(act: Activity, url: String, name: String, size: Long) {
        val dlg = AlertDialog.Builder(act).setTitle("새 버전 받는 중").setMessage("0%").setCancelable(false).show()
        Thread {
            val dir = File(act.cacheDir, "apk").apply { mkdirs() }
            dir.listFiles()?.forEach { it.delete() }  // 예전에 받은 것
            val out = File(dir, name)
            val err = try {
                val c = URL(url).openConnection() as HttpURLConnection
                c.connectTimeout = 15000
                c.readTimeout = 30000
                c.setRequestProperty("User-Agent", "wf-helper-android")
                try {
                    if (c.responseCode !in 200..299) throw RuntimeException("HTTP ${c.responseCode}")
                    val total = if (size > 0) size else c.contentLengthLong
                    var got = 0L
                    var shown = -1
                    c.inputStream.use { inp ->
                        out.outputStream().use { o ->
                            val buf = ByteArray(64 * 1024)
                            while (true) {
                                val n = inp.read(buf)
                                if (n < 0) break
                                o.write(buf, 0, n)
                                got += n
                                val pct = if (total > 0) (got * 100 / total).toInt() else 0
                                if (pct != shown) { shown = pct; act.runOnUiThread { dlg.setMessage("$pct%") } }
                            }
                        }
                    }
                    if (size > 0 && out.length() != size) throw RuntimeException("받은 파일 크기가 다릅니다")
                } finally { c.disconnect() }
                null
            } catch (e: Exception) {
                out.delete()
                e.message ?: "알 수 없는 오류"
            }
            act.runOnUiThread {
                dlg.dismiss()
                if (err != null) {
                    AlertDialog.Builder(act).setTitle("받지 못했습니다").setMessage("인터넷 연결을 확인하고 나중에 다시 해 주세요.\n($err)")
                        .setPositiveButton("확인", null).show()
                } else install(act, out)
            }
        }.start()
    }

    private fun install(act: Activity, f: File) {
        if (Build.VERSION.SDK_INT >= 26 && !act.packageManager.canRequestPackageInstalls()) {
            pending = f
            AlertDialog.Builder(act)
                .setTitle("설치 허용이 한 번 필요합니다")
                .setMessage("다음 화면에서 'WF 도우미'의 [이 출처 허용]을 켜고 뒤로 돌아오면 설치 화면이 열립니다.")
                .setPositiveButton("설정 열기") { _, _ ->
                    try {
                        act.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${act.packageName}")))
                    } catch (e: Exception) { pending = null }
                }
                .setNegativeButton("나중에") { _, _ -> pending = null }
                .show()
            return
        }
        pending = null
        val uri = FileProvider.getUriForFile(act, "${act.packageName}.files", f)
        try {
            act.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
        } catch (e: Exception) { }
    }

    /** 설치 허용 설정에서 돌아왔을 때 (MainActivity.onResume) */
    fun resume(act: Activity) {
        val f = pending ?: return
        if (Build.VERSION.SDK_INT >= 26 && !act.packageManager.canRequestPackageInstalls()) return
        if (f.isFile) install(act, f) else pending = null
    }
}
