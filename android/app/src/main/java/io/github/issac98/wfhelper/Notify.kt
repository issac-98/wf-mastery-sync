package io.github.issac98.wfhelper

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneOffset

/**
 * 커뮤니티 알림 계산 — 휴대폰 웹앱 docs/app.js 의 nMerge · nFetch · nCompute (= PC notify.py) 와 같은 규칙.
 * 한쪽 규칙을 바꾸면 여기도 똑같이 바꿔야 한다.
 *  - 내 글·내가 댓글 단 글의 새 댓글 (글마다 하나로 묶음)
 *  - 내 답 채택 (읽음 기록 acc 에 없는 것)
 *  - (관리자) 새 버그 신고·건의 (건의함 board idea)
 *  - 관리자가 내 글을 고침 (post_edits.by_admin, 서버 설정 v10)
 *  - 안 읽은 업데이트 소식 (사이트의 data/changelog.json 맨 위 버전, 웹에서 본 버전 = setNews 와 다르면 버전마다 한 번)
 * 읽음 기록 {base, read, nread, acc} 은 내 저장 공간(wf_load_data 의 notify)과 이 휴대폰 웹앱이 넘겨준 것을 합친다.
 * 이미 휴대폰 알림을 띄운 것은 alerted 에 적어 두고 다시 안 띄운다 (읽음 처리는 웹 화면에서만).
 *
 * 월드·숙제 알림 (worldAlerts · choresDue) = PC alerts.py · 서버 supabase/functions/push/rules.js 와 같은 규칙.
 * 바로 키티어 '마스터 안 한 것' (baroIndex · baroTodo) = 내 저장 공간의 게임 기록 snapshot + 사이트의 data/mastery.json (하루 기억).
 * 설정은 내 저장 공간의 alerts {at, arb, reward, baro, chores, circuit}.
 */
object Notify {
    private const val WINDOW = 30L * 86400000L
    private const val PREFS = "wfm.notify"

    data class Item(val kind: String, val postId: String, val title: String, val board: String, val at: Long,
                    val who: String, val text: String, val count: Int, val key: String)

    // ---------------------------------------------------------------- 읽음 기록 (nClean · nMerge)
    class State(var base: Long = 0, val read: MutableMap<String, Long> = mutableMapOf(),
                val nread: MutableMap<String, Long> = mutableMapOf(), var acc: MutableSet<String>? = null)

    private fun toLong(v: Any?): Long = when (v) {
        is Number -> maxOf(0L, Math.floor(v.toDouble()).toLong())
        is String -> v.toDoubleOrNull()?.let { maxOf(0L, Math.floor(it).toLong()) } ?: 0L
        else -> 0L
    }

    fun clean(o: JSONObject?): State {
        val s = State()
        if (o == null) return s
        s.base = toLong(o.opt("base"))
        for (k in listOf("read", "nread")) {
            val m = o.optJSONObject(k) ?: continue
            val dst = if (k == "read") s.read else s.nread
            m.keys().forEach { if (it.isNotEmpty()) dst[it] = toLong(m.opt(it)) }
        }
        o.optJSONArray("acc")?.let { a -> s.acc = (0 until a.length()).map { a.opt(it).toString() }.filter { it.isNotEmpty() }.toMutableSet() }
        return s
    }

    fun merge(a: State, b: State): State {
        val bases = listOf(a.base, b.base).filter { it > 0 }
        val out = State(if (bases.isEmpty()) 0 else bases.min(), a.read.toMutableMap(), a.nread.toMutableMap())
        b.read.forEach { (k, v) -> out.read[k] = maxOf(out.read[k] ?: 0, v) }
        b.nread.forEach { (k, v) -> out.nread[k] = maxOf(out.nread[k] ?: 0, v) }
        if (a.acc != null || b.acc != null) out.acc = ((a.acc ?: emptySet()) + (b.acc ?: emptySet())).toMutableSet()
        return out
    }

    // ---------------------------------------------------------------- 서버
    private fun sha256(t: String): String =
        MessageDigest.getInstance("SHA-256").digest(t.toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }

    /** PostgREST 시각 → ms (1ms 아래 버림, JS Date.parse 와 같게) */
    fun ms(iso: String?): Long = try { OffsetDateTime.parse(iso).toInstant().toEpochMilli() } catch (e: Exception) { 0L }

    class Api(private val rest: String, private val key: String, val base: String = "") {
        private val h = mapOf("apikey" to key)
        fun rest(path: String, params: List<Pair<String, String>>): JSONArray = JSONArray(Net.get("$rest/$path?" + Net.query(params), h))
        fun rpc(name: String, args: JSONObject): String = Net.post("$rest/rpc/$name", h, args.toString())
    }

    /** 사이트의 data/meta.json 에서 Supabase 주소·공개 키 (하루에 한 번만 새로 받음) */
    private fun api(ctx: Context): Api {
        val p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        var meta = p.getString("meta", null)
        if (meta == null || System.currentTimeMillis() - p.getLong("metaAt", 0) > 86400000L) {
            try {
                meta = Net.get(Net.SITE + "data/meta.json")
                p.edit().putString("meta", meta).putLong("metaAt", System.currentTimeMillis()).apply()
            } catch (e: Exception) {
                if (meta == null) throw e
            }
        }
        val sb = JSONObject(meta!!).getJSONObject("supabase")
        val rest = sb.optString("rest").ifEmpty { sb.getString("url").trimEnd('/') + "/rest/v1" }
        return Api(rest, sb.getString("key"), sb.optString("url").trimEnd('/'))
    }

    private fun ids(a: JSONArray, field: String = "id"): List<String> = (0 until a.length()).map { a.getJSONObject(it).getString(field) }
    private fun objs(a: JSONArray): List<JSONObject> = (0 until a.length()).map { a.getJSONObject(it) }

    // 사람 태그 (@이름): PC notify.py TAG_CH·tag_names·tagged 와 같게
    private const val TAG_CH = "0-9A-Za-z가-힣_.\\-"
    private val TAG_NAME = Regex("[$TAG_CH]{2,24}")
    private val TAG_CHAR = Regex("[$TAG_CH]")

    /** 내 글·댓글(최근 것부터)에 쓴 이름 중 태그로 찾을 것 (최근 3개) */
    fun tagNames(rows: List<JSONObject>): List<String> {
        val out = mutableListOf<String>()
        for (r in rows) {
            val n = (if (r.isNull("author")) "" else r.optString("author")).trim()
            if (TAG_NAME.matches(n) && out.none { it.lowercase() == n.lowercase() }) out += n
        }
        return out.take(3)
    }

    /** 본문에 '@이름' (대소문자 무시, 뒤에 이름 글자가 더 붙으면 다른 사람) */
    fun tagged(text: String?, names: List<String>): Boolean {
        val low = (text ?: "").lowercase()
        for (n in names) {
            val needle = "@" + n.lowercase()
            var i = low.indexOf(needle)
            while (i >= 0) {
                val j = i + needle.length
                if (j >= low.length || !TAG_CHAR.matches(low[j].toString())) return true
                i = low.indexOf(needle, i + 1)
            }
        }
        return false
    }

    // ---------------------------------------------------------------- 업데이트 소식
    /** 아직 안 본(웹 기준) 새 업데이트 소식. 6시간에 한 번만 받고, 버전마다 한 번만 띄움 */
    private fun news(ctx: Context): Item? {
        val p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (System.currentTimeMillis() - p.getLong("newsAt", 0) < 6 * 3600000L) return null
        val top = JSONObject(Net.get(Net.SITE + "data/changelog.json")).optJSONArray("items")?.optJSONObject(0) ?: return null
        p.edit().putLong("newsAt", System.currentTimeMillis()).apply()
        val v = top.optString("version")
        if (v.isEmpty() || v == p.getString("newsSeen", null) || v == p.getString("newsAlerted", null)) return null
        p.edit().putString("newsAlerted", v).apply()
        val notes = top.optJSONArray("notes")?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList()
        val title = if (v.firstOrNull()?.isDigit() == true) "v$v" else v
        return Item("news", "news", title, "", 1, "", notes.joinToString(" · ").ifEmpty { "새 버전에서 바뀐 것을 확인해 보세요" }, 1, "news:$v")
    }

    fun setNewsSeen(ctx: Context, version: String) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("newsSeen", version).apply()
    }

    // ---------------------------------------------------------------- 확인 → 새로 띄울 알림
    fun check(ctx: Context): List<Item> {
        val login = SecureStore.get(ctx, "login")?.let { JSONObject(it) } ?: return emptyList()
        val n = try { news(ctx) } catch (e: Exception) { null }  // 소식을 못 받아도 커뮤니티 알림은 그대로
        // 내 저장 공간 (읽음 기록·숙제·알림 설정). 못 받으면 null
        val data = try {
            JSONObject(api(ctx).rpc("wf_load_data", JSONObject().put("p_secret", login.optString("secret"))
                .put("p_account", login.optString("acct")).put("p_name", ""))).optJSONObject("data")
        } catch (e: Exception) { null }
        val w = try { worldAndChores(ctx, data) } catch (e: Exception) { emptyList() }
        val c = try { community(ctx, login, data) } catch (e: Exception) { if (n == null && w.isEmpty()) throw e else emptyList() }  // 소식·월드는 이미 '띄움'으로 적었으니 꼭 보냄
        return listOfNotNull(n) + w + c
    }

    private fun community(ctx: Context, login: JSONObject, data: JSONObject?): List<Item> {
        val secret = login.optString("secret")
        if (secret.length < 32) return emptyList()
        val api = api(ctx)
        val me = sha256(secret).take(16)
        val prefs = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

        // 읽음 기록: 이 휴대폰(웹앱이 넘겨줌) + 내 저장 공간
        var st = clean(prefs.getString("local", null)?.let { JSONObject(it) })
        if (data != null) st = merge(st, clean(data.optJSONObject("notify")))
        if (st.base == 0L) return emptyList()  // 아직 앱(웹 화면)에서 알림을 한 번도 안 봄 → 기준 시각이 없음

        val admin = try {
            if (System.currentTimeMillis() - prefs.getLong("adminAt", 0) > 86400000L) {
                val a = JSONObject(api.rpc("wf_whoami", JSONObject().put("p_secret", secret))).optBoolean("admin")
                prefs.edit().putBoolean("admin", a).putLong("adminAt", System.currentTimeMillis()).apply()
            }
            prefs.getBoolean("admin", false)
        } catch (e: Exception) { prefs.getBoolean("admin", false) }

        val now = System.currentTimeMillis()
        val floor = maxOf(st.base, now - WINDOW)
        val since = Instant.ofEpochMilli(floor).toString()
        val mine = api.rest("posts", listOf("select" to "id,title,board,created_at,author", "author_id" to "eq.$me", "order" to "created_at.desc", "limit" to "100"))
        val myc = api.rest("post_comments", listOf("select" to "id,post_id,accepted,author", "author_id" to "eq.$me", "order" to "created_at.desc", "limit" to "300"))
        // 나를 태그한 글·댓글 (본문에 '@내이름')
        val names = tagNames(objs(mine) + objs(myc))
        val cond = "(" + names.joinToString(",") { "body.ilike.*@$it*" } + ")"
        val tposts = if (names.isEmpty()) JSONArray() else api.rest("posts", listOf("select" to "id,title,board,author,created_at,body",
            "author_id" to "neq.$me", "created_at" to "gt.$since", "or" to cond, "order" to "created_at.desc", "limit" to "50"))
        val tcomments = if (names.isEmpty()) JSONArray() else api.rest("post_comments", listOf("select" to "id,post_id,author,created_at,body",
            "author_id" to "neq.$me", "created_at" to "gt.$since", "or" to cond, "order" to "created_at.desc", "limit" to "100"))
        val mineIds = ids(mine)
        val watch = (mineIds + ids(myc, "post_id")).distinct().take(150)
        val comments = if (watch.isEmpty()) JSONArray() else api.rest("post_comments", listOf(
            "select" to "id,post_id,author,author_id,created_at,body", "post_id" to "in.(${watch.joinToString(",")})",
            "author_id" to "neq.$me", "created_at" to "gt.$since", "order" to "created_at.desc", "limit" to "300"))
        val bugs = if (!admin) JSONArray() else api.rest("posts", listOf(
            "select" to "id,title,board,author,author_id,created_at", "board" to "in.(bug,idea)", "author_id" to "neq.$me",
            "created_at" to "gt.$since", "order" to "created_at.desc", "limit" to "50"))
        val edits = if (mineIds.isEmpty()) JSONArray() else try {
            api.rest("post_edits", listOf("select" to "id,post_id,created_at,editor,changes", "post_id" to "in.(${mineIds.joinToString(",")})",
                "by_admin" to "is.true", "editor_id" to "neq.$me", "created_at" to "gt.$since", "order" to "created_at.desc", "limit" to "100"))
        } catch (e: Exception) { JSONArray() }  // 서버 설정 v10 전
        val accepted = objs(myc).filter { it.optBoolean("accepted") }
        val posts = objs(mine).associateBy { it.getString("id") }.toMutableMap()
        objs(tposts).forEach { posts.putIfAbsent(it.getString("id"), it) }
        val acc = st.acc ?: emptySet()
        val need = (objs(comments).map { it.getString("post_id") } + accepted.filter { it.getString("id") !in acc }.map { it.getString("post_id") } +
            objs(tcomments).map { it.getString("post_id") })
            .distinct().filter { it !in posts }
        if (need.isNotEmpty()) objs(api.rest("posts", listOf("select" to "id,title,board,created_at", "id" to "in.(${need.take(150).joinToString(",")})")))
            .forEach { posts[it.getString("id")] = it }

        // nCompute
        val items = mutableListOf<Item>()
        val mineSet = mineIds.toSet()
        fun snip(t: String) = t.split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ").let { if (it.length > 60) it.take(59) + "…" else it }
        // 나를 태그함: 글마다 하나로, 그 글의 '새 댓글' 알림 대신
        val tags = objs(tposts).map { Triple(it.getString("id"), it, ms(it.optString("created_at"))) } +
            objs(tcomments).map { Triple(it.getString("post_id"), it, ms(it.optString("created_at"))) }
        val tg = tags.filter { (pid, t, at) -> posts[pid] != null && at > maxOf(floor, st.read[pid] ?: 0) && tagged(t.optString("body"), names) }
            .groupBy { it.first }
        tg.forEach { (pid, ts) ->
            val p = posts[pid]!!
            val (_, last, at) = ts.maxBy { it.third }
            items += Item("mention", pid, p.optString("title"), p.optString("board"), at, last.optString("author"),
                "${last.optString("author")} 님이 나를 태그했습니다${if (ts.size > 1) " (${ts.size}개)" else ""}: ${snip(last.optString("body"))}",
                ts.size, "mention:$pid")
        }
        objs(comments).groupBy { it.getString("post_id") }.forEach { (pid, cs) ->
            val p = posts[pid] ?: return@forEach
            if (pid in tg) return@forEach
            val fresh = cs.filter { ms(it.optString("created_at")) > maxOf(floor, st.read[pid] ?: 0) }
            if (fresh.isEmpty()) return@forEach
            val last = fresh.maxBy { ms(it.optString("created_at")) }
            val board = p.optString("board")
            val word = if (board == "qna") "답변" else "댓글"
            val body = last.optString("body").split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ").let { if (it.length > 60) it.take(59) + "…" else it }
            items += Item("comment", pid, p.optString("title"), board, ms(last.optString("created_at")), last.optString("author"),
                "${if (pid in mineSet) "내 글" else "댓글 단 글"}에 새 $word${if (fresh.size > 1) " ${fresh.size}개" else ""} · ${last.optString("author")}: $body",
                fresh.size, "comment:$pid")
        }
        if (st.acc != null) for (c in accepted) {
            val cid = c.getString("id")
            val p = posts[c.getString("post_id")] ?: continue
            if (cid in acc) continue
            items += Item("accepted", p.getString("id"), p.optString("title"), p.optString("board"), 1, "", "내 답이 채택되었습니다", 1, "acc:$cid")
        }
        for (b in objs(bugs)) {
            val at = ms(b.optString("created_at"))
            if (at <= maxOf(floor, st.read[b.getString("id")] ?: 0)) continue
            val idea = b.optString("board") == "idea"
            items += Item("bug", b.getString("id"), b.optString("title"), if (idea) "idea" else "bug", at, b.optString("author"),
                "${if (idea) "새 건의" else "새 버그 신고"} · ${b.optString("author")} 님", 1, "bug:${b.getString("id")}")
        }
        objs(edits).groupBy { it.getString("post_id") }.forEach { (pid, es) ->
            val p = posts[pid] ?: return@forEach
            val fresh = es.filter { ms(it.optString("created_at")) > maxOf(floor, st.read[pid] ?: 0) }
            if (fresh.isEmpty()) return@forEach
            val last = fresh.maxBy { ms(it.optString("created_at")) }
            val parts = fresh.flatMap { e -> e.optJSONArray("changes")?.let { a -> (0 until a.length()).map { a.getJSONObject(it) } } ?: emptyList() }
                .distinctBy { it.optString("f") }.joinToString(", ") { "${EDIT_F[it.optString("f")] ?: it.optString("f")} ${EDIT_OP[it.optString("op")] ?: "변경"}" }
            items += Item("edited", pid, p.optString("title"), p.optString("board"), ms(last.optString("created_at")), last.optString("editor"),
                "관리자 ${last.optString("editor")} 님이 내 글을 수정했습니다${if (parts.isNotEmpty()) " · $parts" else ""}", 1, "edit:$pid")
        }

        // 이미 띄운 것 빼기
        val alerted = prefs.getString("alerted", null)?.let { JSONObject(it) } ?: JSONObject()
        val out = items.filter { it.at > alerted.optLong(it.key, 0) }
        out.forEach { alerted.put(it.key, it.at) }
        if (alerted.length() > 500) {  // 오래된 것 정리
            val keep = items.map { it.key }.toSet()
            val keys = alerted.keys().asSequence().toList()
            keys.filter { it !in keep }.take(alerted.length() - 300).forEach { alerted.remove(it) }
        }
        prefs.edit().putString("alerted", alerted.toString()).apply()
        return out.sortedByDescending { it.at }
    }

    // ---------------------------------------------------------------- 월드·숙제 알림 (PC alerts.py 와 같은 규칙)
    private const val LEAD = 60L * 60000L            // 중재: 시작 1시간 전부터
    private const val CHORE_LEAD = 12L * 3600000L    // 숙제: 주간 초기화 12시간 전부터
    private const val STALE = 30L * 60000L           // 이보다 오래된 월드 정보로는 알리지 않음
    private val WORDS = listOf("카탈리스트", "리액터", "포르마", "엑실러스", "니타인", "catalyst", "reactor", "forma", "exilus", "nitain")
    private val PULSE_COST = mapOf("netracell" to 1, "deepArchimedea" to 2, "temporalArchimedea" to 2)

    data class Prefs(val arb: String = "S", val reward: Boolean = true, val baro: Boolean = true, val chores: Boolean = true, val circuit: Boolean = true,
                     val vendor: Boolean = true)

    fun prefsOf(o: JSONObject?): Prefs {
        if (o == null) return Prefs()
        fun b(k: String) = if (o.opt(k) is Boolean) o.getBoolean(k) else true
        val arb = o.optString("arb").takeIf { it in listOf("S", "SA", "off") } ?: "S"
        return Prefs(arb, b("reward"), b("baro"), b("chores"), b("circuit"), b("vendor"))
    }

    private fun tiersOf(arb: String) = when (arb) { "SA" -> setOf("S", "A"); "off" -> emptySet(); else -> setOf("S") }

    private fun ceilDiv(a: Long, b: Long): Long = Math.ceil(a.toDouble() / b).toLong()

    fun weekStart(now: Long): Long {
        val d = Instant.ofEpochMilli(now).atZone(ZoneOffset.UTC).toLocalDate()
        return d.minusDays((d.dayOfWeek.value - 1).toLong()).atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli()
    }

    fun weekKey(now: Long): String = "W" + Instant.ofEpochMilli(weekStart(now)).atZone(ZoneOffset.UTC).toLocalDate().toString()

    /** 월드 정보 → 지금 알릴 것 (key 마다 한 번) */
    fun worldAlerts(w: JSONObject?, p: Prefs, now: Long, snap: JSONObject? = null, ux: Map<String, Pair<String, String>>? = null): List<Item> {
        if (w == null || now - toLong(w.opt("fetchedAt")) > STALE) return emptyList()
        val out = mutableListOf<Item>()
        val tiers = tiersOf(p.arb)
        val a = w.optJSONObject("arbitration")
        val list = mutableListOf<JSONObject>()
        a?.optJSONObject("current")?.let { list += it }
        for (k in listOf("next", "best")) a?.optJSONArray(k)?.let { arr -> (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }.forEach { list += it } }
        val seen = mutableSetOf<Long>()
        for (x in list) {
            val start = toLong(x.opt("start")); val exp = toLong(x.opt("expiry"))
            if (start in seen || x.optString("tier") !in tiers || !(start - now <= LEAD && now < exp)) continue
            seen += start
            val whenTxt = if (start > now) "${ceilDiv(start - now, 60000L)}분 뒤 시작" else "진행 중"
            out += Item("world", "world", "${x.optString("tier")}티어 중재 · $whenTxt", "", 1, "",
                "${x.optString("mission")} · ${x.optString("node")} · ${x.optString("enemy")}", 1, "arb:$start")
        }
        if (p.reward) w.optJSONArray("alerts")?.let { arr ->
            for (i in 0 until arr.length()) {
                val x = arr.optJSONObject(i) ?: continue
                val exp = toLong(x.opt("expiry"))
                if (exp <= now) continue
                val rw = x.optJSONArray("rewards")?.let { r -> (0 until r.length()).map { r.opt(it).toString() } } ?: emptyList()
                val low = rw.joinToString(" ").lowercase()
                if (WORDS.any { low.contains(it) })
                    out += Item("world", "world", "좋은 보상 얼럿", "", 1, "",
                        "${rw.joinToString(", ")} · ${x.optString("mission")} · ${x.optString("node")}", 1, "alert:${x.optString("node")}:$exp")
            }
        }
        val b = w.optJSONObject("baro")
        if (p.baro && b != null && toLong(b.opt("activation")) <= now && now < toLong(b.opt("expiry"))) {
            val n = b.optJSONArray("items")?.length() ?: 0
            val todo = if (snap != null && ux != null) baroTodo(b.optJSONArray("items"), snap, ux) else emptyList()
            val k = todo.size
            out += Item("world", "world", if (k > 0) "바로 키티어 도착 · 마스터 안 한 것 ${k}개" else "바로 키티어 도착", "", 1, "",
                b.optString("location") + (if (n > 0) " · 물건 ${n}개" else "") +
                    (if (k > 0) " · " + todo.take(3).joinToString(", ") + (if (k > 3) " 외 ${k - 3}개" else "") else ""),
                1, "baro:${toLong(b.opt("activation"))}")
        }
        val c = w.optJSONObject("circuit")
        if (p.circuit && c != null && toLong(c.opt("activation")) <= now && now < toLong(c.opt("expiry"))) {
            val (frames, goods) = circuitTodo(c, snap)
            if (frames.isNotEmpty() || goods.isNotEmpty()) {
                val parts = (if (frames.isNotEmpty()) listOf("마스터 안 한 워프레임 " + frames.joinToString(", ")) else emptyList()) +
                    (if (goods.isNotEmpty()) listOf("좋은 인카논 " + goods.joinToString(", ")) else emptyList())
                out += Item("world", "world", "두비리 순환로 이번 주 보상", "", 1, "", parts.joinToString(" · "), 1, "circuit:${toLong(c.opt("activation"))}")
            }
        }
        val v = w.optJSONObject("vendors")
        if (p.vendor && v != null) out += vendorAlerts(v, now)
        return out
    }

    /** 코다·테넷 상인: 월드 vendors(위키 사용자 제보) 중 이번 순환 보너스 50% 이상 → 상인마다 순환에 한 번 (rules.js vendorAlerts) */
    const val VENDOR_HOT = 50.0
    fun vendorAlerts(v: JSONObject, now: Long): List<Item> {
        val out = mutableListOf<Item>()
        fun num(x: Any?): Double = if (x is Number && x.toDouble().isFinite()) x.toDouble() else 0.0
        fun pctTxt(x: Double): String = if (x == Math.floor(x) && Math.abs(x) < 1e15) x.toLong().toString() else x.toString()
        for ((kind, label) in listOf("coda" to "코다 무기", "tenet" to "테넷 근접 무기")) {
            val x = v.optJSONObject(kind) ?: continue
            val items = x.optJSONArray("items") ?: continue
            val start = toLong(x.opt("start"))
            if (!(start <= now && now < toLong(x.opt("expiry")))) continue
            val hot = (0 until items.length()).mapNotNull { items.optJSONObject(it) }.filter { num(it.opt("pct")) >= VENDOR_HOT }
            if (hot.isNotEmpty())
                out += Item("world", "world", "$label 보너스 50% 넘음", "", 1, "",
                    hot.joinToString(" · ") { "${it.opt("name") as? String ?: ""} ${it.opt("el") as? String ?: ""} ${pctTxt(num(it.opt("pct")))}%" },
                    1, "vendor:$kind:$start")
        }
        return out
    }

    /** 순환로: (일반 워프레임 중 게임 기록 코드가 n·p 인 것, 강철의 길 인카논 중 좋은 것 — 강력 추천은 이름 뒤에 표시) (rules.js circuitTodo) */
    fun circuitTodo(c: JSONObject, snap: JSONObject?): Pair<List<String>, List<String>> {
        val its = snap?.optJSONObject("items") ?: JSONObject()
        val frames = mutableListOf<String>(); val goods = mutableListOf<String>()
        c.optJSONArray("normal")?.let { arr ->
            for (i in 0 until arr.length()) {
                val x = arr.optJSONObject(i) ?: continue
                val k = jsStr(x.opt("k"))
                if (k.isEmpty() || !its.has(k)) continue
                val v = (its.opt(k) as? JSONArray)?.opt(0) as? JSONArray ?: continue
                val code = v.opt(0)
                if (code == "n" || code == "p") frames += jsStr(x.opt("name"))
            }
        }
        c.optJSONArray("hard")?.let { arr ->
            for (i in 0 until arr.length()) {
                val x = arr.optJSONObject(i) ?: continue
                val g = x.opt("g") as? Int ?: continue
                if (g >= 1) goods += jsStr(x.opt("name")) + (if (g >= 2) " (강력 추천)" else "")
            }
        }
        return frames to goods
    }

    // ---------------------------------------------------------------- 바로 키티어: 내가 마스터 안 한 물건 (rules.js baroIndex · baroTodo)
    /** data/mastery.json ({열쇠: [[u…], …] | {b: […], p: […]}}) → {u: (열쇠, "b"|"p"|"")} (먼저 나온 것) */
    fun baroIndex(mx: JSONObject): Map<String, Pair<String, String>> {
        val out = LinkedHashMap<String, Pair<String, String>>()
        fun add(spec: Any?, k: String, part: String) {
            val us = (spec as? JSONArray)?.opt(0) as? JSONArray ?: return
            for (i in 0 until us.length()) { val u = us.opt(i) as? String ?: continue; if (u !in out) out[u] = k to part }
        }
        for (k in mx.keys()) {
            when (val v = mx.opt(k)) {
                is JSONArray -> add(v, k, "")
                is JSONObject -> for (part in listOf("b", "p")) add(v.opt(part), k, part)
            }
        }
        return out
    }

    /** 바로 물건(u) 중 게임 기록(snapshot.items 코드)이 n(안 함)·p(랭크 중)인 것의 이름 (바로가 늘어놓은 순서) */
    fun baroTodo(items: JSONArray?, snap: JSONObject, ux: Map<String, Pair<String, String>>): List<String> {
        val its = snap.optJSONObject("items") ?: JSONObject()
        val out = mutableListOf<String>()
        if (items == null) return out
        for (i in 0 until items.length()) {
            val x = items.optJSONObject(i) ?: continue
            val hit = ux[jsStr(x.opt("u"))] ?: continue
            var v: Any? = if (its.has(hit.first)) its.opt(hit.first) else null
            if (hit.second.isNotEmpty()) v = (v as? JSONArray)?.opt(if (hit.second == "p") 1 else 0)
            val code = (v as? JSONArray)?.opt(0)
            if (code == "n" || code == "p") out += jsStr(x.opt("name"))
        }
        return out
    }

    private fun jsStr(v: Any?): String = if (v == null || v == JSONObject.NULL) "" else v.toString()

    /** 사이트의 data/mastery.json → baroIndex (파일로 하루 기억, 못 받으면 예전 것) */
    private fun baroUx(ctx: Context, now: Long): Map<String, Pair<String, String>>? {
        val f = java.io.File(ctx.filesDir, "mastery.json")
        val prefs = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (!f.exists() || now - prefs.getLong("mxAt", 0L) > 86400000L) try {
            val txt = Net.get(Net.SITE + "data/mastery.json")
            JSONObject(txt)  // 깨진 것은 저장하지 않음
            f.writeText(txt)
            prefs.edit().putLong("mxAt", now).apply()
        } catch (e: Exception) { /* 예전 것 그대로 */ }
        return try { baroIndex(JSONObject(f.readText())) } catch (e: Exception) { null }
    }

    private fun weeksBetween(a: String, b: String): Long = try {
        maxOf(0L, java.time.temporal.ChronoUnit.DAYS.between(java.time.LocalDate.parse(a.drop(1)), java.time.LocalDate.parse(b.drop(1))) / 7)
    } catch (e: Exception) { 0L }

    /** 남은 주간 숙제 이름 (PC chores.py 의 주간·입장권·탐색 펄스 계산과 같게) */
    fun choresLeft(d: JSONObject?, now: Long): List<String> {
        if (d == null) return emptyList()
        val items = d.optJSONArray("items") ?: return emptyList()
        val wk = weekKey(now)
        val prog = d.optJSONObject("progress") ?: JSONObject()
        val left = mutableListOf<String>()
        for (i in 0 until items.length()) {
            val x = items.optJSONObject(i) ?: continue
            if (x.optBoolean("graduated")) continue
            val p = prog.optJSONObject(x.optString("id")) ?: JSONObject()
            when (x.optString("cycle")) {
                "weekly" -> {
                    val cnt = if (p.optString("period") == wk) toLong(p.opt("count")) else 0L
                    if (cnt < maxOf(1L, toLong(x.opt("max")).takeIf { v -> v > 0 } ?: 1L)) left += x.optString("name")
                }
                "tickets" -> {
                    val per = minOf(20L, maxOf(1L, toLong(x.opt("perWeek")).takeIf { v -> v > 0 } ?: 3L))
                    val cap = maxOf(per, minOf(99L, toLong(x.opt("cap")).takeIf { v -> v > 0 } ?: per * 2))
                    var tickets: Long
                    if (!p.has("left")) tickets = per
                    else {
                        tickets = toLong(p.opt("left"))
                        val weeks = weeksBetween(p.optString("week").ifEmpty { wk }, wk)
                        if (weeks > 0) tickets = minOf(cap, tickets + per * weeks)
                        tickets = maxOf(0L, minOf(cap, tickets))
                    }
                    val must = maxOf(0L, tickets + per - cap)
                    if (must > 0) left += "${x.optString("name")} (${must}장)"
                }
            }
        }
        val pu = d.optJSONObject("pulses") ?: JSONObject()
        var used = 0L
        if (pu.optString("period") == wk) {
            used = toLong(pu.opt("netracell")) * PULSE_COST["netracell"]!! +
                (if (pu.optBoolean("deepArchimedea")) PULSE_COST["deepArchimedea"]!! else 0) +
                (if (pu.optBoolean("temporalArchimedea")) PULSE_COST["temporalArchimedea"]!! else 0)
        }
        if (5 - used > 0) left += "탐색 펄스 ${5 - used}개"
        return left
    }

    /** 주간 초기화 12시간 전부터 남은 주간 숙제가 있으면 (그 주에 한 번) */
    fun choresDue(d: JSONObject?, p: Prefs, now: Long): List<Item> {
        if (!p.chores) return emptyList()
        val reset = weekStart(now) + 7L * 86400000L
        if (!(reset - CHORE_LEAD <= now && now < reset)) return emptyList()
        val left = choresLeft(d, now)
        if (left.isEmpty()) return emptyList()
        val more = if (left.size > 4) " 외 ${left.size - 4}개" else ""
        return listOf(Item("chores", "chores", "주간 숙제 마감까지 ${ceilDiv(reset - now, 3600000L)}시간", "", 1, "",
            "남은 것: " + left.take(4).joinToString(", ") + more, 1, "chores:${weekKey(now)}"))
    }

    /** 월드 정보(서버 world_cache, 10분보다 오래됐으면 Edge Function world) + 내 숙제 → 아직 안 띄운 것 */
    private fun worldAndChores(ctx: Context, data: JSONObject?): List<Item> {
        val prefs = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        data?.optJSONObject("alerts")?.let { prefs.edit().putString("alerts", it.toString()).apply() }  // 못 받을 때를 위해 기억
        val p = prefsOf(data?.optJSONObject("alerts") ?: prefs.getString("alerts", null)?.let { JSONObject(it) })
        val now = System.currentTimeMillis()
        val items = mutableListOf<Item>()
        if (p.arb != "off" || p.reward || p.baro || p.circuit || p.vendor) {
            val api = api(ctx)
            var w: JSONObject? = null
            var at = 0L
            try {
                val r = JSONObject(api.rpc("wf_get_world", JSONObject()))
                w = r.optJSONObject("data"); at = toLong(r.opt("fetched_at"))
            } catch (e: Exception) { /* 아래에서 새로 */ }
            val old = w != null && (!w.has("circuit") || !w.has("vendors"))  // 예전 PC가 올린 것엔 순환로(2.28 이하)·상인 보너스(2.36 이하)가 없음 → 함수가 붙여 줌
            if ((w == null || now - at > 10 * 60000L || old) && api.base.isNotEmpty()) try {
                val r = JSONObject(Net.get(api.base + "/functions/v1/world"))
                val d = r.optJSONObject("data")
                if (toLong(r.opt("fetched_at")) > at || (old && d?.has("circuit") == true && (w?.has("vendors") != true || d.has("vendors")))) w = d
            } catch (e: Exception) { /* 예전 것 그대로 */ }
            val snap = data?.optJSONObject("snapshot")
            val ux = if (snap != null && (w?.optJSONObject("baro")?.optJSONArray("items")?.length() ?: 0) > 0) baroUx(ctx, now) else null
            items += worldAlerts(w, p, now, snap, ux)
        }
        // 숙제 알림은 PC 만 (2.32.0, 사용자가 정함 — 휴대폰은 숙제 탭이 없음). choresDue 는 남겨 둠
        // 이미 띄운 것 빼기 (key 마다 한 번, 2주 지난 기록은 지움)
        val sent = prefs.getString("wsent", null)?.let { JSONObject(it) } ?: JSONObject()
        val out = items.filter { !sent.has(it.key) }
        out.forEach { sent.put(it.key, now) }
        sent.keys().asSequence().toList().filter { now - sent.optLong(it) > 14 * 86400000L }.forEach { sent.remove(it) }
        prefs.edit().putString("wsent", sent.toString()).apply()
        return out
    }

    private val EDIT_F = mapOf("title" to "제목", "body" to "내용", "mods" to "모드", "arcanes" to "아케인", "shards" to "샤드",
        "forma" to "포르마", "link" to "링크", "images" to "사진")
    private val EDIT_OP = mapOf("add" to "추가", "mod" to "변경", "del" to "삭제")

    /** 웹앱이 넘겨준 이 휴대폰의 읽음 기록 */
    fun setLocal(ctx: Context, json: String?) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("local", json).apply()
    }

    fun clearAll(ctx: Context) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().clear().apply()
    }
}
