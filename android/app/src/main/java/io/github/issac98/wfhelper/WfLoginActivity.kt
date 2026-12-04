package io.github.issac98.wfhelper

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.TypedValue
import android.view.Gravity
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import org.json.JSONObject
import java.net.URLDecoder
import kotlin.concurrent.thread

/**
 * PC 없이 처음 시작하기: 진짜 warframe.com 로그인 화면을 열어 사용자가 직접 로그인하게 하고,
 * 로그인하면 warframe.com 이 넣어 두는 'user-info' 쿠키에서 계정 번호(user_id)만 읽는다 (PC login.py 와 같은 방법).
 * - 비밀번호는 warframe.com 페이지에만 입력한다. 이 화면은 입력 내용을 읽지 않는다.
 * - 위에 지금 주소(호스트)를 항상 보여 준다.
 * - 시작할 때·끝날 때 쿠키를 지워서 로그인 상태를 남기지 않는다 (웹앱은 쿠키를 안 씀).
 * - 닉네임은 공식 프로필(getProfileViewingData, 한 번만)에서. 못 받으면 빈 값.
 * 결과: RESULT_OK + EXTRA_RESULT = {"id": "<24자리>", "name": "<닉네임>"}
 */
class WfLoginActivity : ComponentActivity() {
    companion object {
        const val EXTRA_RESULT = "result"
        private const val LOGIN_URL = "https://www.warframe.com/login"
        private const val PROFILE = "https://api.warframe.com/cdn/getProfileViewingData.php?playerId="
        private val ID_RE = Regex("^[0-9a-f]{24}$")

        /** 쿠키 문자열 "a=b; user-info=%7B...%7D" → 계정 번호 */
        fun accountId(cookies: String?): String? {
            for (part in (cookies ?: "").split(";")) {
                val kv = part.trim()
                if (!kv.startsWith("user-info=")) continue
                val id = try {
                    JSONObject(URLDecoder.decode(kv.removePrefix("user-info="), "UTF-8")).optString("user_id").lowercase()
                } catch (e: Exception) { "" }
                if (ID_RE.matches(id)) return id
            }
            return null
        }

        /** 공식 프로필의 닉네임 (게임 아이콘 글자 빼기, profile.py 와 같게) */
        fun displayName(id: String): String = try {
            val o = JSONObject(Net.get(PROFILE + id))
            val body = o.optJSONArray("Results")?.optJSONObject(0) ?: o
            body.optString("DisplayName").filter { it.code !in 0xE000..0xF8FF }.trim().take(40)
        } catch (e: Exception) { "" }
    }

    private lateinit var web: WebView
    private lateinit var host: TextView
    private val ui = Handler(Looper.getMainLooper())
    private var done = false

    private val poll = object : Runnable {
        override fun run() {
            if (done) return
            val id = accountId(CookieManager.getInstance().getCookie("https://www.warframe.com"))
            if (id != null) finishWith(id) else ui.postDelayed(this, 1000)
        }
    }

    private fun dp(v: Int) = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), resources.displayMetrics).toInt()

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(Color.parseColor("#11141a")) }
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(14), dp(8), dp(8), dp(8))
        }
        host = TextView(this).apply {
            setTextColor(Color.WHITE)
            textSize = 15f
            typeface = Typeface.DEFAULT_BOLD
            text = "🔒 www.warframe.com"
        }
        val hint = TextView(this).apply {
            setTextColor(Color.parseColor("#9aa3b2"))
            textSize = 12f
            text = "워프레임 홈페이지에 로그인하면 자동으로 닫힙니다"
        }
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; addView(host); addView(hint) }
        bar.addView(col, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        bar.addView(Button(this).apply { text = "취소"; setOnClickListener { cancel() } })
        web = WebView(this)
        root.addView(bar, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        root.addView(web, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        setContentView(root)

        web.settings.apply {
            javaScriptEnabled = true      // 로그인 페이지가 씀
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
        }
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean =
                req.url.scheme != "https"  // https 만 (로그인 과정의 다른 주소도 위 칸에 그대로 보임)

            override fun onPageStarted(view: WebView, url: String?, favicon: android.graphics.Bitmap?) {
                val u = Uri.parse(url ?: "")
                host.text = (if (u.scheme == "https") "🔒 " else "⚠ ") + (u.host ?: "")
            }
        }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() { if (web.canGoBack()) web.goBack() else cancel() }
        })
        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().removeAllCookies {
            web.loadUrl(LOGIN_URL)
            ui.postDelayed(poll, 1500)
        }
    }

    private fun finishWith(id: String) {
        done = true
        host.text = "확인하는 중…"
        thread {
            val name = displayName(id)
            ui.post {
                clearCookies()
                setResult(Activity.RESULT_OK, Intent().putExtra(EXTRA_RESULT, JSONObject().put("id", id).put("name", name).toString()))
                finish()
            }
        }
    }

    private fun cancel() {
        done = true
        clearCookies()
        setResult(Activity.RESULT_CANCELED)
        finish()
    }

    private fun clearCookies() {
        CookieManager.getInstance().removeAllCookies(null)
        CookieManager.getInstance().flush()
    }

    override fun onDestroy() {
        ui.removeCallbacks(poll)
        web.destroy()
        super.onDestroy()
    }
}
