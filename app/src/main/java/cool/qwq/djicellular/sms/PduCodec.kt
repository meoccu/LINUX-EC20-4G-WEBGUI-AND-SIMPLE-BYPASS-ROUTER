package cool.qwq.djicellular.sms

/**
 * Pure Kotlin GSM 03.40 SMS PDU encoder/decoder (supports GSM 7-bit, 8-bit, UCS-2 Chinese, and UDH concat).
 * Free of android.* imports for future cross-platform reuse.
 */
object PduCodec {
    data class DecodedSms(
        val sender: String,
        val body: String,
        val timestampMs: Long,
        val concatRef: Int? = null,
        val concatTotal: Int = 1,
        val concatSeq: Int = 1,
    )

    private const val GSM7_DEFAULT =
        "@£\$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\u001BÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"

    fun encodeSubmitPdu(destination: String, message: String): Pair<String, Int> {
        val clean = destination.trim()
        val international = clean.startsWith("+")
        val digits = clean.removePrefix("+").filter { it.isDigit() }
        val toa = if (international) 0x91 else 0x81
        val oaLen = digits.length
        val semiOctets = encodeSemiOctets(digits)

        val needUcs2 = message.any { it.code > 0x7F }
        val dcs = if (needUcs2) 0x08 else 0x00
        val userBytes: ByteArray
        val udl: Int
        if (needUcs2) {
            userBytes = message.toByteArray(Charsets.UTF_16BE)
            udl = userBytes.size
        } else {
            userBytes = packGsm7(message)
            udl = message.length
        }

        val sb = StringBuilder()
        sb.append("00") // Use default SMSC stored on SIM
        sb.append("11") // SMS-SUBMIT, VP relative
        sb.append("00") // TP-MR auto
        sb.append(oaLen.toHexByte())
        sb.append(toa.toHexByte())
        sb.append(semiOctets)
        sb.append("00") // TP-PID
        sb.append(dcs.toHexByte())
        sb.append("A7") // TP-VP: 24h
        sb.append(udl.toHexByte())
        sb.append(userBytes.toHex())
        val pdu = sb.toString().uppercase()
        // AT+CMGS length excludes the leading SMSC length byte (0x00)
        val tpduLength = (pdu.length / 2) - 1
        return pdu to tpduLength
    }

    fun decodeDeliverPdu(hexPdu: String): DecodedSms? {
        val bytes = hexToBytes(hexPdu.trim()) ?: return null
        if (bytes.size < 10) return null
        var idx = 0
        val smscLen = bytes[idx].toInt() and 0xFF
        idx += 1 + smscLen
        if (idx >= bytes.size) return null

        val firstOctet = bytes[idx++].toInt() and 0xFF
        val hasUdh = (firstOctet and 0x40) != 0

        val oaDigitLen = bytes[idx++].toInt() and 0xFF
        if (idx >= bytes.size) return null
        val oaType = bytes[idx++].toInt() and 0xFF
        val oaBytes = (oaDigitLen + 1) / 2
        if (idx + oaBytes > bytes.size) return null
        val sender = if ((oaType and 0x70) == 0x50) {
            unpackGsm7(bytes.copyOfRange(idx, idx + oaBytes), (oaBytes * 8) / 7, 0)
        } else {
            val digits = decodeSemiOctets(bytes, idx, oaDigitLen)
            if ((oaType and 0x70) == 0x10) "+$digits" else digits
        }
        idx += oaBytes
        if (idx + 9 > bytes.size) return null

        idx++ // TP-PID
        val dcs = bytes[idx++].toInt() and 0xFF
        // Skip 7-byte TP-SCTS (use current clock if malformed)
        val tsMs = parseScts(bytes, idx)
        idx += 7

        val udl = bytes[idx++].toInt() and 0xFF
        val udData = bytes.copyOfRange(idx, bytes.size)

        var udhLen = 0
        var concatRef: Int? = null
        var concatTotal = 1
        var concatSeq = 1
        if (hasUdh && udData.isNotEmpty()) {
            udhLen = 1 + (udData[0].toInt() and 0xFF)
            if (udhLen <= udData.size) {
                var u = 1
                while (u + 1 < udhLen) {
                    val iei = udData[u].toInt() and 0xFF
                    val ielen = udData[u + 1].toInt() and 0xFF
                    if (iei == 0x00 && ielen == 3 && u + 4 < udhLen) {
                        concatRef = udData[u + 2].toInt() and 0xFF
                        concatTotal = udData[u + 3].toInt() and 0xFF
                        concatSeq = udData[u + 4].toInt() and 0xFF
                    } else if (iei == 0x08 && ielen == 4 && u + 5 < udhLen) {
                        concatRef = ((udData[u + 2].toInt() and 0xFF) shl 8) or (udData[u + 3].toInt() and 0xFF)
                        concatTotal = udData[u + 4].toInt() and 0xFF
                        concatSeq = udData[u + 5].toInt() and 0xFF
                    }
                    u += 2 + ielen
                }
            }
        }

        val alphabet = (dcs shr 2) and 0x03
        val body = when (alphabet) {
            2 -> {
                val payload = if (udhLen in 1..udData.size) udData.copyOfRange(udhLen, udData.size) else udData
                String(payload, Charsets.UTF_16BE)
            }
            1 -> {
                val payload = if (udhLen in 1..udData.size) udData.copyOfRange(udhLen, udData.size) else udData
                String(payload, Charsets.ISO_8859_1)
            }
            else -> {
                val fillBits = if (udhLen > 0) (7 - ((udhLen * 8) % 7)) % 7 else 0
                val payload = if (udhLen in 1..udData.size) udData.copyOfRange(udhLen, udData.size) else udData
                val septetSkip = if (udhLen > 0) (udhLen * 8 + fillBits) / 7 else 0
                val chars = (udl - septetSkip).coerceAtLeast(0)
                unpackGsm7(payload, chars, fillBits)
            }
        }
        return DecodedSms(sender, body, tsMs, concatRef, concatTotal, concatSeq)
    }

    private fun packGsm7(text: String): ByteArray {
        val septets = text.map { ch ->
            val i = GSM7_DEFAULT.indexOf(ch)
            if (i >= 0) i else '?'.code
        }
        val outLen = (septets.size * 7 + 7) / 8
        val out = ByteArray(outLen)
        var bitPos = 0
        for (s in septets) {
            val byteIdx = bitPos / 8
            val bitOff = bitPos % 8
            out[byteIdx] = (out[byteIdx].toInt() or ((s shl bitOff) and 0xFF)).toByte()
            if (bitOff > 1 && byteIdx + 1 < out.size) {
                out[byteIdx + 1] = (out[byteIdx + 1].toInt() or (s ushr (8 - bitOff))).toByte()
            }
            bitPos += 7
        }
        return out
    }

    private fun unpackGsm7(data: ByteArray, septetCount: Int, startBitOffset: Int): String {
        val sb = StringBuilder()
        var bitPos = startBitOffset
        for (i in 0 until septetCount) {
            val byteIdx = bitPos / 8
            val bitOff = bitPos % 8
            if (byteIdx >= data.size) break
            var value = (data[byteIdx].toInt() and 0xFF) ushr bitOff
            if (bitOff > 1 && byteIdx + 1 < data.size) {
                value = value or ((data[byteIdx + 1].toInt() and 0xFF) shl (8 - bitOff))
            }
            val code = value and 0x7F
            sb.append(if (code < GSM7_DEFAULT.length) GSM7_DEFAULT[code] else '?')
            bitPos += 7
        }
        return sb.toString()
    }

    private fun encodeSemiOctets(digits: String): String {
        val padded = if (digits.length % 2 == 1) "${digits}F" else digits
        val sb = StringBuilder()
        var i = 0
        while (i < padded.length) {
            sb.append(padded[i + 1]).append(padded[i])
            i += 2
        }
        return sb.toString()
    }

    private fun decodeSemiOctets(bytes: ByteArray, offset: Int, digitCount: Int): String {
        val sb = StringBuilder()
        var produced = 0
        var i = offset
        while (i < bytes.size && produced < digitCount) {
            val b = bytes[i].toInt() and 0xFF
            val lo = b and 0x0F
            val hi = (b ushr 4) and 0x0F
            if (lo <= 9 && produced < digitCount) {
                sb.append(lo)
                produced++
            }
            if (hi <= 9 && produced < digitCount) {
                sb.append(hi)
                produced++
            }
            i++
        }
        return sb.toString()
    }

    private fun parseScts(bytes: ByteArray, offset: Int): Long {
        if (offset + 7 > bytes.size) return System.currentTimeMillis()
        fun bcd(b: Byte): Int {
            val v = b.toInt() and 0xFF
            return (v and 0x0F) * 10 + ((v ushr 4) and 0x0F)
        }
        val year = 2000 + bcd(bytes[offset])
        val month = bcd(bytes[offset + 1]).coerceIn(1, 12)
        val day = bcd(bytes[offset + 2]).coerceIn(1, 31)
        val hour = bcd(bytes[offset + 3]).coerceIn(0, 23)
        val min = bcd(bytes[offset + 4]).coerceIn(0, 59)
        val sec = bcd(bytes[offset + 5]).coerceIn(0, 59)
        return try {
            val cal = java.util.Calendar.getInstance().apply {
                set(year, month - 1, day, hour, min, sec)
            }
            cal.timeInMillis
        } catch (_: Exception) {
            System.currentTimeMillis()
        }
    }

    private fun Int.toHexByte(): String = "%02X".format(this and 0xFF)

    private fun ByteArray.toHex(): String = joinToString("") { "%02X".format(it.toInt() and 0xFF) }

    private fun hexToBytes(hex: String): ByteArray? {
        if (hex.isEmpty() || hex.length % 2 != 0) return null
        return try {
            ByteArray(hex.length / 2) { i ->
                hex.substring(i * 2, i * 2 + 2).toInt(16).toByte()
            }
        } catch (_: NumberFormatException) {
            null
        }
    }
}
