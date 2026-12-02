package io.github.issac98.wfhelper

import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/** 작은 HTTP 도우미 (Supabase PostgREST · GitHub). 오류면 예외. */
object Net {
    const val SITE = "https://issac-98.github.io/wf-mastery-sync/"

    fun get(url: String, headers: Map<String, String> = emptyMap()): String = call("GET", url, headers, null)

    fun post(url: String, headers: Map<String, String>, body: String): String = call("POST", url, headers, body)

    private fun call(method: String, url: String, headers: Map<String, String>, body: String?): String {
        val c = URL(url).openConnection() as HttpURLConnection
        try {
            c.requestMethod = method
            c.connectTimeout = 15000
            c.readTimeout = 20000
            c.setRequestProperty("Accept", "application/json")
            c.setRequestProperty("User-Agent", "wf-helper-android")
            headers.forEach { (k, v) -> c.setRequestProperty(k, v) }
            if (body != null) {
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json")
                c.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            }
            val code = c.responseCode
            val text = (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() } ?: ""
            if (code !in 200..299) throw RuntimeException("HTTP $code $text".take(300))
            return text
        } finally {
            c.disconnect()
        }
    }

    /** PostgREST 쿼리 문자열: 값은 인코딩하되 , ( ) * 는 그대로 (웹앱 rest() 와 같게) */
    fun query(params: List<Pair<String, String>>): String = params.joinToString("&") { (k, v) ->
        k + "=" + URLEncoder.encode(v, "UTF-8").replace("%2C", ",").replace("%28", "(").replace("%29", ")").replace("%2A", "*")
    }
}
