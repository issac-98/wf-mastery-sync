package io.github.issac98.wfhelper

import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.net.Uri
import org.json.JSONObject

/**
 * 새 APK 안내: GitHub 최신 릴리스에 붙은 wf-helper-android-<버전>.apk 가 지금 버전보다 높으면 [받기]를 띄운다.
 * 받기는 휴대폰 브라우저로 (설치 권한을 따로 요구하지 않게). 6시간에 한 번만 확인.
 */
object Updater {
    private const val API = "https://api.github.com/repos/issac-98/wf-mastery-sync/releases/latest"
    private val APK = Regex("^wf-helper-android-(\\d+(?:\\.\\d+)*)\\.apk$")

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
                    val v = APK.find(a.optString("name"))?.groupValues?.get(1) ?: continue
                    if (!newer(v, BuildConfig.VERSION_NAME)) return@Thread
                    val url = a.optString("browser_download_url")
                    act.runOnUiThread {
                        if (act.isFinishing) return@runOnUiThread
                        AlertDialog.Builder(act)
                            .setTitle("새 버전이 있어요")
                            .setMessage("WF 도우미 앱 $v 이 나왔어요 (지금 ${BuildConfig.VERSION_NAME}).\n[받기]를 누르고 받은 파일을 열어 설치하면 돼요.")
                            .setPositiveButton("받기") { _, _ ->
                                try { act.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } catch (e: Exception) { }
                            }
                            .setNegativeButton("나중에", null)
                            .show()
                    }
                    return@Thread
                }
            } catch (e: Exception) { /* 다음에 다시 */ }
        }.start()
    }
}
