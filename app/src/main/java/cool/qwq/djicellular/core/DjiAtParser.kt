package cool.qwq.djicellular.core

/**
 * Pure Kotlin AT response parsers and DJI identity classifiers.
 * Free of android.* imports so it can be reused directly across Android and future iOS targets.
 */
object DjiAtParser {
    private val CSQ_REGEX = Regex("""\+CSQ:\s*(\d+)\s*,\s*(\d+)""")
    private val QNWINFO_REGEX = Regex("""\+QNWINFO:\s*"([^"]*)"\s*,\s*"([^"]*)"\s*,\s*"([^"]*)"\s*,\s*(\d+)""")
    private val QENG_REGEX = Regex("""\+QENG:\s*"servingcell"[^\r\n]*""")
    private val USBNET_REGEX = Regex("""\+QCFG:\s*"usbnet"\s*,\s*(\d+)""", RegexOption.IGNORE_CASE)
    private val COPS_REGEX = Regex("""\+COPS:\s*\d+\s*,\s*\d+\s*,\s*"([^"]*)${'"'}""")
    private val IMEI_REGEX = Regex("""\b(\d{15})\b""")
    private val ICCID_REGEX = Regex("""(?:\+QCCID:\s*|\+CCID:\s*|\b)(89\d{16,20})\b""")
    private val APN_REGEX = Regex("""\+CGDCONT:\s*1\s*,\s*"[^"]*"\s*,\s*"([^"]*)${'"'}""")
    private val CLIP_REGEX = Regex("""\+CLIP:\s*"([^"]+)${'"'}""")
    private val CLCC_REGEX = Regex("""\+CLCC:\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*"([^"]*)")?""")
    private val CMGL_REGEX = Regex("""\+CMGL:\s*(\d+)\s*,\s*(\d+)\s*,[^,]*,\s*(\d+)\s*\r?\n([0-9A-Fa-f]+)""")
    private val OTP_REGEX_1 = Regex("""(?:验证码|校验码|动态码|确认码|安全码|code|OTP)[^\dA-Za-z]{0,8}(\d{4,8})""", RegexOption.IGNORE_CASE)
    private val OTP_REGEX_2 = Regex("""(\d{4,8})[^\d]{0,12}(?:为您的|是您的|验证码|校验码|动态码|有效)""")
    private val SIG_REGEX = Regex("""【([^】]{2,18})】|\[([^\]]{2,18})]""")

    fun hasOk(resp: String): Boolean =
        resp.lineSequence().any { it.trim().equals("OK", ignoreCase = true) }

    fun hasError(resp: String): Boolean =
        resp.contains("ERROR", ignoreCase = true)

    fun isAllowedDjiDevice(
        vendorId: Int,
        productId: Int,
        productName: String = "",
        model: String = "",
        firmware: String = "",
    ): Boolean {
        val text = "$productName $model $firmware".lowercase()
        // Explicitly reject standard Quectel EC20 / EC25 / EC21 hardware on the DJI-only branch.
        if (DjiConstants.REJECTED_NON_DJI_MARKERS.any { text.contains(it) }) {
            return false
        }
        if (vendorId == DjiConstants.DJI_VENDOR_ID) {
            return true
        }
        if (vendorId == DjiConstants.SWITCHED_VENDOR_ID && productId == DjiConstants.SWITCHED_PRODUCT_ID) {
            // Only accept switched 2c7c:0125 when identity confirms DJI customized firmware.
            return DjiConstants.DJI_FIRMWARE_MARKERS.any { text.contains(it) }
        }
        return false
    }

    fun parseModelAndFirmware(atiResp: String, cgmrResp: String = ""): Pair<String, String> {
        var model = ""
        var fw = ""
        for (raw in atiResp.lineSequence()) {
            val ln = raw.trim()
            if (ln.isEmpty() || ln.equals("OK", true) || ln.startsWith("AT", true)) continue
            if (ln.startsWith("Revision:", true)) {
                fw = ln.substringAfter(':').trim()
            } else if (model.isEmpty() && ln.lowercase() !in setOf("quectel", "fibocom", "zte")) {
                model = ln
            }
        }
        if (fw.isEmpty() && cgmrResp.isNotBlank()) {
            fw = cgmrResp.lineSequence()
                .map { it.trim() }
                .firstOrNull { it.isNotEmpty() && !it.equals("OK", true) && !it.startsWith("AT", true) }
                .orEmpty()
        }
        return model to fw
    }

    fun parseCsq(resp: String): Triple<Int?, Int?, Int?> {
        val m = CSQ_REGEX.find(resp) ?: return Triple(null, null, null)
        val rssi = m.groupValues[1].toIntOrNull() ?: return Triple(null, null, null)
        if (rssi !in 0..31) return Triple(null, null, 0)
        val dbm = -113 + 2 * rssi
        val bars = when {
            rssi >= 20 -> 4
            rssi >= 14 -> 3
            rssi >= 8 -> 2
            rssi > 0 -> 1
            else -> 0
        }
        return Triple(rssi, dbm, bars)
    }

    data class ServingCellInfo(
        val band: String = "",
        val cellId: String = "",
        val rsrp: Int? = null,
        val rsrq: Int? = null,
        val sinr: Int? = null,
    )

    fun parseServingCell(resp: String): ServingCellInfo? {
        val m = QENG_REGEX.find(resp) ?: return null
        val parts = m.value.split(',').map { it.trim().trim('"') }
        if (parts.size < 17 || !parts[2].equals("LTE", true)) return null
        return ServingCellInfo(
            band = if (parts[9].isNotBlank()) "LTE B${parts[9]}" else "",
            cellId = parts[6],
            rsrp = parts[13].toIntOrNull(),
            rsrq = parts[14].toIntOrNull(),
            sinr = parts[16].toIntOrNull(),
        )
    }

    fun parseQnwinfoBand(resp: String): String {
        val m = QNWINFO_REGEX.find(resp) ?: return ""
        return m.groupValues[3]
    }

    fun parseUsbNetMode(resp: String): DjiUsbNetMode? {
        val m = USBNET_REGEX.find(resp) ?: return null
        return DjiUsbNetMode.fromCode(m.groupValues[1].toIntOrNull())
    }

    fun parseCpinReady(resp: String): Boolean? {
        val up = resp.uppercase()
        return when {
            up.contains("+CPIN:") -> up.contains("READY")
            up.contains("CME ERROR: 10") -> false
            else -> null
        }
    }

    fun parseCarrier(resp: String): String {
        val m = COPS_REGEX.find(resp) ?: return ""
        val raw = m.groupValues[1].trim()
        return when (raw) {
            "46000", "46002", "46004", "46007", "46008" -> "中国移动"
            "46001", "46006", "46009" -> "中国联通"
            "46003", "46005", "46011" -> "中国电信"
            "46015" -> "中国广电"
            else -> raw
        }
    }

    fun resolveAutoApn(carrier: String, iccid: String = ""): String {
        val c = carrier.lowercase()
        return when {
            carrier.contains("联通") || c.contains("unicom") || iccid.startsWith("898601") || iccid.startsWith("898606") || iccid.startsWith("898609") -> "3gnet"
            carrier.contains("电信") || c.contains("telecom") || iccid.startsWith("898603") || iccid.startsWith("898611") -> "ctnet"
            carrier.contains("广电") || c.contains("cbn") || iccid.startsWith("898615") -> "cbnet"
            else -> "cmnet"
        }
    }

    fun parseImei(resp: String): String = IMEI_REGEX.find(resp)?.groupValues?.get(1).orEmpty()

    fun parseIccid(resp: String): String = ICCID_REGEX.find(resp)?.groupValues?.get(1).orEmpty()

    fun parseApn(resp: String): String = APN_REGEX.find(resp)?.groupValues?.get(1).orEmpty()

    fun parseClip(line: String): String? = CLIP_REGEX.find(line)?.groupValues?.get(1)

    data class ClccCall(val index: Int, val direction: Int, val state: Int, val number: String)

    fun parseClcc(resp: String): List<ClccCall> =
        CLCC_REGEX.findAll(resp).map { m ->
            ClccCall(
                index = m.groupValues[1].toIntOrNull() ?: 1,
                direction = m.groupValues[2].toIntOrNull() ?: 0,
                state = m.groupValues[3].toIntOrNull() ?: 0, // 0=active, 1=held, 2=dialing, 3=alerting, 4=incoming
                number = m.groupValues[6],
            )
        }.toList()

    data class RawPduSms(val index: Int, val stat: Int, val hexPdu: String)

    fun parseCmglPdu(resp: String): List<RawPduSms> =
        CMGL_REGEX.findAll(resp).map { m ->
            RawPduSms(
                index = m.groupValues[1].toIntOrNull() ?: -1,
                stat = m.groupValues[2].toIntOrNull() ?: 0,
                hexPdu = m.groupValues[4].trim(),
            )
        }.toList()

    fun extractOtp(text: String): Pair<String?, String?> {
        val code = OTP_REGEX_1.find(text)?.groupValues?.get(1)
            ?: OTP_REGEX_2.find(text)?.groupValues?.get(1)
            ?: return null to null
        val sm = SIG_REGEX.find(text)
        val sig = sm?.groupValues?.get(1)?.ifBlank { null }
            ?: sm?.groupValues?.get(2)?.ifBlank { null }
            ?: "短信验证"
        return code to sig
    }

    fun maskPhone(phone: String): String {
        return phone.replace(Regex("(?<!\\d)(1[3-9]\\d)\\d{4}(\\d{4})(?!\\d)"), "$1****$2")
    }

    fun maskId(id: String): String {
        return if (id.length >= 10) "${id.take(4)}${"*".repeat(id.length - 8)}${id.takeLast(4)}" else id
    }
}
