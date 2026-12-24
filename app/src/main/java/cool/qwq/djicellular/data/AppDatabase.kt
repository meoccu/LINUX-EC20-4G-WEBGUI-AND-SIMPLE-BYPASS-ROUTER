package cool.qwq.djicellular.data

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import cool.qwq.djicellular.core.AppSettings
import cool.qwq.djicellular.core.BlacklistEntry
import cool.qwq.djicellular.core.CallRecord
import cool.qwq.djicellular.core.DjiAtParser
import cool.qwq.djicellular.core.DjiUsbNetMode
import cool.qwq.djicellular.core.SmsRecord
import org.json.JSONArray
import org.json.JSONObject

/**
 * Clean local SQLite storage for SMS, Call Records, Blacklist, and App Settings.
 * Uses framework SQLiteOpenHelper to avoid kapt/ksp codegen complexity.
 */
class AppDatabase(context: Context) : SQLiteOpenHelper(context, "dji_cellular.db", null, 1) {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE sms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT NOT NULL,
                body TEXT NOT NULL,
                incoming INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                read INTEGER NOT NULL DEFAULT 0,
                otp_code TEXT,
                otp_source TEXT,
                radar_dismissed INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'submitted'
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT NOT NULL,
                direction TEXT NOT NULL,
                duration_sec INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT ''
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE blacklist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pattern TEXT NOT NULL UNIQUE,
                label TEXT NOT NULL DEFAULT '',
                block_calls INTEGER NOT NULL DEFAULT 1,
                block_sms INTEGER NOT NULL DEFAULT 1
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """.trimIndent(),
        )
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) = Unit

    // --- SMS ---
    fun insertSms(phone: String, body: String, incoming: Boolean, status: String = if (incoming) "received" else "submitted", ts: Long = System.currentTimeMillis()): Long {
        val (otp, src) = if (incoming) DjiAtParser.extractOtp(body) else (null to null)
        val cv = ContentValues().apply {
            put("phone", phone)
            put("body", body)
            put("incoming", if (incoming) 1 else 0)
            put("created_at", ts)
            put("read", if (incoming) 0 else 1)
            put("otp_code", otp)
            put("otp_source", src)
            put("radar_dismissed", 0)
            put("status", status)
        }
        return writableDatabase.insert("sms", null, cv)
    }

    fun listSms(): List<SmsRecord> {
        val out = mutableListOf<SmsRecord>()
        readableDatabase.rawQuery("SELECT * FROM sms ORDER BY created_at DESC", null).use { c ->
            while (c.moveToNext()) {
                out.add(
                    SmsRecord(
                        id = c.getLong(c.getColumnIndexOrThrow("id")),
                        phone = c.getString(c.getColumnIndexOrThrow("phone")),
                        body = c.getString(c.getColumnIndexOrThrow("body")),
                        incoming = c.getInt(c.getColumnIndexOrThrow("incoming")) == 1,
                        createdAtMs = c.getLong(c.getColumnIndexOrThrow("created_at")),
                        read = c.getInt(c.getColumnIndexOrThrow("read")) == 1,
                        otpCode = c.getString(c.getColumnIndexOrThrow("otp_code")),
                        otpSource = c.getString(c.getColumnIndexOrThrow("otp_source")),
                        radarDismissed = c.getInt(c.getColumnIndexOrThrow("radar_dismissed")) == 1,
                        status = c.getString(c.getColumnIndexOrThrow("status")),
                    ),
                )
            }
        }
        return out
    }

    fun dismissOtpRadar(smsId: Long) {
        // Only hides from OTP radar; underlying SMS is NEVER deleted.
        val cv = ContentValues().apply { put("radar_dismissed", 1) }
        writableDatabase.update("sms", cv, "id=?", arrayOf(smsId.toString()))
    }

    fun markThreadRead(phone: String) {
        val cv = ContentValues().apply { put("read", 1) }
        writableDatabase.update("sms", cv, "phone=?", arrayOf(phone))
    }

    fun deleteSmsByPhones(phones: Collection<String>) {
        phones.forEach { writableDatabase.delete("sms", "phone=?", arrayOf(it)) }
    }

    // --- Calls ---
    fun insertCall(phone: String, direction: String, durationSec: Int, note: String = "", ts: Long = System.currentTimeMillis()): Long {
        val cv = ContentValues().apply {
            put("phone", phone)
            put("direction", direction)
            put("duration_sec", durationSec)
            put("created_at", ts)
            put("note", note)
        }
        return writableDatabase.insert("calls", null, cv)
    }

    fun listCalls(): List<CallRecord> {
        val out = mutableListOf<CallRecord>()
        readableDatabase.rawQuery("SELECT * FROM calls ORDER BY created_at DESC LIMIT 200", null).use { c ->
            while (c.moveToNext()) {
                out.add(
                    CallRecord(
                        id = c.getLong(c.getColumnIndexOrThrow("id")),
                        phone = c.getString(c.getColumnIndexOrThrow("phone")),
                        direction = c.getString(c.getColumnIndexOrThrow("direction")),
                        durationSec = c.getInt(c.getColumnIndexOrThrow("duration_sec")),
                        createdAtMs = c.getLong(c.getColumnIndexOrThrow("created_at")),
                        note = c.getString(c.getColumnIndexOrThrow("note")),
                    ),
                )
            }
        }
        return out
    }

    fun deleteCalls(ids: Collection<Long>) {
        ids.forEach { writableDatabase.delete("calls", "id=?", arrayOf(it.toString())) }
    }

    // --- Blacklist ---
    fun addBlacklist(pattern: String, label: String, blockCalls: Boolean, blockSms: Boolean) {
        val cv = ContentValues().apply {
            put("pattern", pattern.trim())
            put("label", label.trim())
            put("block_calls", if (blockCalls) 1 else 0)
            put("block_sms", if (blockSms) 1 else 0)
        }
        writableDatabase.insertWithOnConflict("blacklist", null, cv, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun listBlacklist(): List<BlacklistEntry> {
        val out = mutableListOf<BlacklistEntry>()
        readableDatabase.rawQuery("SELECT * FROM blacklist ORDER BY id DESC", null).use { c ->
            while (c.moveToNext()) {
                out.add(
                    BlacklistEntry(
                        id = c.getLong(c.getColumnIndexOrThrow("id")),
                        pattern = c.getString(c.getColumnIndexOrThrow("pattern")),
                        label = c.getString(c.getColumnIndexOrThrow("label")),
                        blockCalls = c.getInt(c.getColumnIndexOrThrow("block_calls")) == 1,
                        blockSms = c.getInt(c.getColumnIndexOrThrow("block_sms")) == 1,
                    ),
                )
            }
        }
        return out
    }

    fun deleteBlacklist(id: Long) {
        writableDatabase.delete("blacklist", "id=?", arrayOf(id.toString()))
    }

    fun matchesBlacklist(phone: String, isCall: Boolean): Boolean {
        val clean = phone.trim()
        return listBlacklist().any { rule ->
            val enabled = if (isCall) rule.blockCalls else rule.blockSms
            if (!enabled) return@any false
            if (rule.pattern.endsWith("*")) clean.startsWith(rule.pattern.dropLast(1)) else clean == rule.pattern
        }
    }

    // --- Settings ---
    private fun getSetting(key: String, default: String): String {
        readableDatabase.rawQuery("SELECT value FROM settings WHERE key=?", arrayOf(key)).use { c ->
            return if (c.moveToFirst()) c.getString(0) else default
        }
    }

    private fun putSetting(key: String, value: String) {
        val cv = ContentValues().apply {
            put("key", key)
            put("value", value)
        }
        writableDatabase.insertWithOnConflict("settings", null, cv, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun loadSettings(): AppSettings = AppSettings(
        autoApn = getSetting("auto_apn", "true").toBoolean(),
        manualApn = getSetting("manual_apn", ""),
        themeMode = getSetting("theme_mode", "system"),
        privacyMask = getSetting("privacy_mask", "false").toBoolean(),
        otpRadarEnabled = getSetting("otp_radar_enabled", "true").toBoolean(),
        blockUnknownCalls = getSetting("block_unknown_calls", "false").toBoolean(),
        blockOverseasCalls = getSetting("block_overseas_calls", "false").toBoolean(),
        autoClearModemSms = getSetting("auto_clear_modem_sms", "false").toBoolean(),
        preferredDataMode = getSetting("preferred_data_mode", DjiUsbNetMode.RNDIS.code.toString()).toIntOrNull() ?: DjiUsbNetMode.RNDIS.code,
    )

    fun saveSettings(s: AppSettings) {
        putSetting("auto_apn", s.autoApn.toString())
        putSetting("manual_apn", s.manualApn)
        putSetting("theme_mode", s.themeMode)
        putSetting("privacy_mask", s.privacyMask.toString())
        putSetting("otp_radar_enabled", s.otpRadarEnabled.toString())
        putSetting("block_unknown_calls", s.blockUnknownCalls.toString())
        putSetting("block_overseas_calls", s.blockOverseasCalls.toString())
        putSetting("auto_clear_modem_sms", s.autoClearModemSms.toString())
        putSetting("preferred_data_mode", s.preferredDataMode.toString())
    }

    fun exportBackupJson(): String {
        val root = JSONObject()
        val s = loadSettings()
        root.put(
            "settings",
            JSONObject().apply {
                put("auto_apn", s.autoApn)
                put("manual_apn", s.manualApn)
                put("theme_mode", s.themeMode)
                put("privacy_mask", s.privacyMask)
                put("otp_radar_enabled", s.otpRadarEnabled)
                put("block_unknown_calls", s.blockUnknownCalls)
                put("block_overseas_calls", s.blockOverseasCalls)
                put("auto_clear_modem_sms", s.autoClearModemSms)
                put("preferred_data_mode", s.preferredDataMode)
            },
        )
        root.put(
            "blacklist",
            JSONArray().apply {
                listBlacklist().forEach {
                    put(
                        JSONObject()
                            .put("pattern", it.pattern)
                            .put("label", it.label)
                            .put("block_calls", it.blockCalls)
                            .put("block_sms", it.blockSms),
                    )
                }
            },
        )
        root.put(
            "sms",
            JSONArray().apply {
                listSms().forEach {
                    put(
                        JSONObject()
                            .put("phone", it.phone)
                            .put("body", it.body)
                            .put("incoming", it.incoming)
                            .put("created_at", it.createdAtMs),
                    )
                }
            },
        )
        return root.toString(2)
    }
}
