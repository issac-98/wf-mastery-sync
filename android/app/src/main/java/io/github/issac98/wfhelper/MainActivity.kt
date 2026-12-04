package io.github.issac98.wfhelper

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat
import org.json.JSONObject

/**
 * 휴대폰 웹앱(GitHub Pages)을 그대로 보여 주는 화면. 화면·기능은 웹에서 바꾸면 앱도 바뀐다.
 * 앱이 더 해 주는 것: 로그인 열쇠를 암호화해서 받아 두고 앱을 닫아도 알림(NotifyWorker), 새 APK 안내(Updater).
 */
class MainActivity : ComponentActivity() {
    companion object {
        const val EXTRA_POST = "post"
        private const val HOST = "issac-98.github.io"
        private const val PATH = "/wf-mastery-sync"
    }

    private lateinit var web: WebView
    @Volatile private var onSite = false        // 지금 우리 사이트를 보고 있을 때만 연결 함수가 동작
    private var fileCb: ValueCallback<Array<Uri>>? = null
    private var pendingPost: String? = null
    private var loaded = false

    private val pickFiles = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        fileCb?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(r.resultCode, r.data))
        fileCb = null
    }
    private val askNotify = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }
    // PC 없이 처음 시작하기: warframe.com 로그인 → 계정 번호·닉네임을 웹앱에 넘김 (취소면 null)
    private val wfLogin = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        val res = if (r.resultCode == RESULT_OK) r.data?.getStringExtra(WfLoginActivity.EXTRA_RESULT) else null
        web.evaluateJavascript("window.wfmSignup && window.wfmSignup(${res ?: "null"})", null)
    }

    private fun ours(url: String?): Boolean {
        val u = Uri.parse(url ?: return false)
        return u.scheme == "https" && u.host == HOST && (u.path ?: "").startsWith(PATH)
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        web = WebView(this)
        setContentView(web)
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true       // 웹앱의 localStorage (로그인·캐시)
            allowFileAccess = false
            allowContentAccess = false
            userAgentString = "$userAgentString WfHelperApp/${BuildConfig.VERSION_NAME}"
        }
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean {
                val url = req.url.toString()
                if (ours(url)) return false
                // 위키·마켓·참고 링크 등은 휴대폰 브라우저로
                try { startActivity(Intent(Intent.ACTION_VIEW, req.url)) } catch (e: Exception) { }
                return true
            }

            override fun onPageStarted(view: WebView, url: String?, favicon: android.graphics.Bitmap?) {
                onSite = ours(url)
            }

            override fun onPageFinished(view: WebView, url: String?) {
                onSite = ours(url)
                loaded = true
                pendingPost?.let { openPost(it) }
                pendingPost = null
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(view: WebView, cb: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                fileCb?.onReceiveValue(null)
                fileCb = cb
                return try {
                    pickFiles.launch(params.createIntent())
                    true
                } catch (e: Exception) {
                    fileCb = null
                    false
                }
            }
        }
        web.addJavascriptInterface(Bridge(applicationContext), "WfmAndroid")

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                // 웹에서 열린 창(글·글쓰기·사진)부터 닫고, 닫을 게 없으면 앱 끝내기
                web.evaluateJavascript("window.wfmBack ? window.wfmBack() : false") { r ->
                    if (r != "true") {
                        if (web.canGoBack()) web.goBack() else finish()
                    }
                }
            }
        })

        if (savedInstanceState == null || web.restoreState(savedInstanceState) == null) web.loadUrl(Net.SITE)
        handle(intent)
        NotifyWorker.channel(this)
        Updater.check(this)
    }

    override fun onResume() {
        super.onResume()
        Updater.resume(this)  // '설치 허용' 설정에서 돌아왔으면 이어서 설치 화면
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        web.saveState(outState)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    /** 알림을 눌러서 열림 → 그 글 열기 */
    private fun handle(intent: Intent?) {
        val post = intent?.getStringExtra(EXTRA_POST) ?: return
        intent.removeExtra(EXTRA_POST)
        if (loaded) openPost(post) else pendingPost = post
    }

    private fun openPost(id: String) {
        web.evaluateJavascript("window.wfmOpenPost && window.wfmOpenPost(${JSONObject.quote(id)})", null)
    }

    private fun askNotifyPermission() {
        if (Build.VERSION.SDK_INT < 33) return
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return
        val p = getSharedPreferences("wfm.app", Context.MODE_PRIVATE)
        if (p.getBoolean("askedNotify", false)) return  // 한 번만 묻기 (거절하면 설정에서 켤 수 있음)
        p.edit().putBoolean("askedNotify", true).apply()
        askNotify.launch(Manifest.permission.POST_NOTIFICATIONS)
    }

    /** 웹앱 → 앱 연결 (window.WfmAndroid). 우리 사이트를 보고 있을 때만 받는다. */
    inner class Bridge(private val ctx: Context) {
        @JavascriptInterface
        fun version(): String = BuildConfig.VERSION_NAME

        @JavascriptInterface
        fun setLogin(json: String) {
            if (!onSite) return
            val o = try { JSONObject(json) } catch (e: Exception) { return }
            if (o.optString("secret").length < 32) return
            val keep = JSONObject().put("id", o.optString("id")).put("secret", o.optString("secret")).put("acct", o.optString("acct"))
            if (SecureStore.get(ctx, "login") != keep.toString()) SecureStore.put(ctx, "login", keep.toString())
            NotifyWorker.start(ctx)
            runOnUiThread { askNotifyPermission() }
        }

        @JavascriptInterface
        fun clearLogin() {
            if (!onSite) return
            SecureStore.put(ctx, "login", null)
            Notify.clearAll(ctx)
            NotifyWorker.stop(ctx)
        }

        @JavascriptInterface
        fun setNotify(json: String) {
            if (!onSite) return
            Notify.setLocal(ctx, json)
        }

        /** PC 없이 처음 시작하기 (웹앱의 [워프레임 계정으로 시작하기]) */
        @JavascriptInterface
        fun wfLogin() {
            if (!onSite) return
            runOnUiThread { wfLogin.launch(Intent(this@MainActivity, WfLoginActivity::class.java)) }
        }

        /** 내 정보의 [앱 업데이트 확인] (1.3.0~). 웹은 "ok" 가 오면 이 기능이 있는 앱으로 안다 */
        @JavascriptInterface
        fun checkUpdate(): String {
            if (!onSite) return ""
            runOnUiThread { Updater.check(this@MainActivity, manual = true) }
            return "ok"
        }

        /** 웹에서 본 업데이트 소식 버전 (같은 소식을 휴대폰 알림으로 다시 안 띄움) */
        @JavascriptInterface
        fun setNews(version: String) {
            if (!onSite) return
            Notify.setNewsSeen(ctx, version)
        }
    }
}
