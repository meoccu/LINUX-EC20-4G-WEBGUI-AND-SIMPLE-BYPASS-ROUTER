package cool.qwq.djicellular.voice

import cool.qwq.djicellular.core.ActiveCallUi
import cool.qwq.djicellular.core.CallPhase
import cool.qwq.djicellular.core.DjiAtParser
import cool.qwq.djicellular.core.ModemAtTransport
import cool.qwq.djicellular.core.VoiceAudioBridge
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/**
 * Real AT call signaling controller for DJI 4G modules.
 * Honestly probes USB Audio Class + AT+QPCMV? — never fakes voice audio when the dongle lacks PCM channels.
 */
class DjiVoiceController(
    private val transport: ModemAtTransport,
    private val audioBridge: VoiceAudioBridge,
    private val onCallFinished: (phone: String, direction: String, durationSec: Int, note: String) -> Unit,
) {
    private val _callState = MutableStateFlow(ActiveCallUi())
    val callState: StateFlow<ActiveCallUi> = _callState

    private var pcmSupportedByAt: Boolean = false

    suspend fun probeVoiceCapability(): Boolean {
        val resp = transport.sendCommand("AT+QPCMV?", 1500L)
        pcmSupportedByAt = DjiAtParser.hasOk(resp) && !DjiAtParser.hasError(resp)
        return pcmSupportedByAt && audioBridge.isAudioSupported()
    }

    fun isAudioReady(): Boolean = pcmSupportedByAt && audioBridge.isAudioSupported()

    suspend fun dial(phone: String): Result<Unit> {
        val cleaned = phone.trim().filter { it.isDigit() || it in "+*#" }
        if (cleaned.isEmpty()) return Result.failure(IllegalArgumentException("请输入电话号码"))
        if (!transport.isOpen()) return Result.failure(IllegalStateException("DJI 4G 模块未连接"))
        if (_callState.value.phase != CallPhase.IDLE) return Result.failure(IllegalStateException("当前已有通话"))

        val resp = transport.sendCommand("ATD$cleaned;", 3500L)
        if (!DjiAtParser.hasOk(resp) || DjiAtParser.hasError(resp)) {
            return Result.failure(IllegalStateException("模组未接受拨号指令（当前固件可能不支持语音呼叫）"))
        }

        val audioReady = isAudioReady()
        val hint = if (audioReady) {
            "呼叫中"
        } else {
            "信令已拨出 · 未检测到 USB 语音流通道"
        }
        _callState.value = ActiveCallUi(
            phase = CallPhase.DIALING,
            phone = cleaned,
            incoming = false,
            startedAtMs = System.currentTimeMillis(),
            audioAvailable = audioReady,
            statusHint = hint,
        )
        return Result.success(Unit)
    }

    suspend fun answer(): Result<Unit> {
        val cur = _callState.value
        if (cur.phase != CallPhase.RINGING) return Result.failure(IllegalStateException("当前无来电"))
        val resp = transport.sendCommand("ATA", 2500L)
        if (!DjiAtParser.hasOk(resp)) return Result.failure(IllegalStateException("未能确认接听指令"))

        val audioOk = isAudioReady() && audioBridge.startAudio()
        _callState.value = cur.copy(
            phase = CallPhase.ACTIVE,
            answeredAtMs = System.currentTimeMillis(),
            audioAvailable = audioOk,
            statusHint = if (audioOk) "通话中" else "已接听信令（无 USB 音频通道）",
        )
        return Result.success(Unit)
    }

    suspend fun hangup() {
        val cur = _callState.value
        if (cur.phase == CallPhase.IDLE) return
        if (transport.isOpen()) {
            transport.sendCommand("ATH", 2000L)
        }
        audioBridge.stopAudio()
        val dur = if (cur.answeredAtMs > 0L) {
            ((System.currentTimeMillis() - cur.answeredAtMs) / 1000L).toInt().coerceAtLeast(0)
        } else {
            0
        }
        val dir = when {
            cur.phase == CallPhase.ACTIVE && cur.incoming -> "in"
            cur.phase == CallPhase.ACTIVE && !cur.incoming -> "out"
            cur.incoming -> "missed"
            else -> "out"
        }
        onCallFinished(cur.phone, dir, dur, cur.statusHint)
        _callState.value = ActiveCallUi()
    }

    suspend fun toggleMute(): Result<Unit> {
        val cur = _callState.value
        if (cur.phase != CallPhase.ACTIVE) return Result.failure(IllegalStateException("当前未接通"))
        val target = !cur.muted
        val resp = transport.sendCommand("AT+CMUT=${if (target) 1 else 0}", 1500L)
        if (!DjiAtParser.hasOk(resp)) return Result.failure(IllegalStateException("静音指令未获确认"))
        audioBridge.setMuted(target)
        _callState.value = cur.copy(muted = target)
        return Result.success(Unit)
    }

    suspend fun toggleHold(): Result<Unit> {
        val cur = _callState.value
        if (cur.phase != CallPhase.ACTIVE) return Result.failure(IllegalStateException("当前未接通"))
        val resp = transport.sendCommand("AT+CHLD=2", 1500L)
        if (!DjiAtParser.hasOk(resp)) return Result.failure(IllegalStateException("保持指令未获确认"))
        _callState.value = cur.copy(held = !cur.held)
        return Result.success(Unit)
    }

    suspend fun sendDtmf(digit: Char): Result<Unit> {
        if (_callState.value.phase != CallPhase.ACTIVE) return Result.failure(IllegalStateException("当前未接通"))
        if (digit !in "0123456789*#") return Result.failure(IllegalArgumentException("无效按键"))
        val resp = transport.sendCommand("AT+VTS=\"$digit\"", 1500L)
        return if (DjiAtParser.hasOk(resp)) Result.success(Unit) else Result.failure(IllegalStateException("DTMF 未获确认"))
    }

    suspend fun pollCallState() {
        val cur = _callState.value
        if (cur.phase == CallPhase.IDLE || !transport.isOpen()) return
        val resp = transport.sendCommand("AT+CLCC", 1500L)
        val calls = DjiAtParser.parseClcc(resp)
        if (calls.isEmpty()) {
            hangup()
            return
        }
        val active = calls.firstOrNull { it.state == 0 }
        if (active != null && cur.phase == CallPhase.DIALING) {
            val audioOk = isAudioReady() && audioBridge.startAudio()
            _callState.value = cur.copy(
                phase = CallPhase.ACTIVE,
                answeredAtMs = System.currentTimeMillis(),
                audioAvailable = audioOk,
                statusHint = if (audioOk) "通话中" else "已接通信令（无 USB 音频通道）",
            )
        }
    }
}

/**
 * Default bridge used when no USB Audio Class endpoint exists on the DJI 4G module.
 */
class NoopAudioBridge(private val usbAudioAvailable: () -> Boolean) : VoiceAudioBridge {
    override fun isAudioSupported(): Boolean = usbAudioAvailable()
    override fun startAudio(): Boolean = false
    override fun stopAudio() {}
    override fun setMuted(muted: Boolean) {}
}
