package cool.qwq.djicellular.core

/**
 * Pure Kotlin models and constants for DJI 4G cellular modules.
 * Intentionally free of android.* imports for future cross-platform (iOS) reuse.
 */
object DjiConstants {
    const val DJI_VENDOR_ID = 0x2CA3
    const val DJI_PRODUCT_ID = 0x4006

    // Switched DJI modules may enumerate under this VID/PID; strictly validated by firmware markers.
    const val SWITCHED_VENDOR_ID = 0x2C7C
    const val SWITCHED_PRODUCT_ID = 0x0125

    val DJI_FIRMWARE_MARKERS = listOf("qdc507", "dji", "baiwang", "eg25-g", "eg25g")
    val REJECTED_NON_DJI_MARKERS = listOf("ec20", "ec25", "ec21")

    const val OTP_RADAR_TTL_SECONDS = 30L
}

enum class DjiUsbNetMode(val code: Int, val title: String, val summary: String) {
    DJI_PRIVATE(0, "短信 / AT 模式 (0)", "默认私有描述符，适合短信、信号查询与 AT 控制"),
    RNDIS(1, "RNDIS USB 网卡 (1)", "通用远程 NDIS 网卡，供免 root VPN 隧道桥接上网"),
    CDC_ECM(2, "CDC-ECM (2)", "以太网控制模型（部分桌面/旧版 Linux 支持）"),
    CDC_NCM(3, "CDC-NCM (3)", "网络控制模型（较新系统内核支持）"),
    MBIM(4, "MBIM (4)", "移动宽带接口模型（实验性）");

    companion object {
        fun fromCode(code: Int?): DjiUsbNetMode? = entries.firstOrNull { it.code == code }
    }
}

enum class ConnectionState {
    DISCONNECTED,
    AWAITING_PERMISSION,
    PROBING,
    REJECTED_NON_DJI,
    CONNECTED,
    ERROR,
}

enum class DataTunnelState {
    STOPPED,
    WAITING_USB_NET_MODE,
    WAITING_INTERFACE,
    WAITING_DHCP,
    CONNECTED,
    ERROR,
}

enum class CallPhase {
    IDLE,
    DIALING,
    RINGING,
    ACTIVE,
}

data class ModemTelemetry(
    val model: String = "",
    val firmware: String = "",
    val vidPid: String = "",
    val imei: String = "",
    val iccid: String = "",
    val carrier: String = "",
    val simInserted: Boolean? = null,
    val csq: Int? = null,
    val bars: Int? = null,
    val rsrp: Int? = null,
    val rsrq: Int? = null,
    val sinr: Int? = null,
    val band: String = "",
    val cellId: String = "",
    val apn: String = "",
    val usbNetMode: DjiUsbNetMode? = null,
    val imsRegistered: Boolean? = null,
    val usbAudioPresent: Boolean = false,
    val voiceCommandSupported: Boolean = false,
    val radioEnabled: Boolean = true,
    val dataAttached: Boolean? = null,
    val interfaceInfo: String = "",
    val updatedAtMs: Long = 0L,
) {
    val voiceAudioReady: Boolean get() = usbAudioPresent && voiceCommandSupported
}

data class SmsRecord(
    val id: Long = 0L,
    val phone: String,
    val body: String,
    val incoming: Boolean,
    val createdAtMs: Long,
    val read: Boolean = false,
    val otpCode: String? = null,
    val otpSource: String? = null,
    val radarDismissed: Boolean = false,
    val status: String = "submitted",
)

data class CallRecord(
    val id: Long = 0L,
    val phone: String,
    val direction: String, // "in" | "out" | "missed"
    val durationSec: Int,
    val createdAtMs: Long,
    val note: String = "",
)

data class BlacklistEntry(
    val id: Long = 0L,
    val pattern: String,
    val label: String = "",
    val blockCalls: Boolean = true,
    val blockSms: Boolean = true,
)

data class LogEntry(
    val timestampMs: Long,
    val level: String, // "INFO" | "TX" | "RX" | "WARN" | "ERR"
    val message: String,
)

data class AppSettings(
    val autoApn: Boolean = true,
    val manualApn: String = "",
    val themeMode: String = "system", // "system" | "light" | "dark"
    val privacyMask: Boolean = false,
    val otpRadarEnabled: Boolean = true,
    val blockUnknownCalls: Boolean = false,
    val blockOverseasCalls: Boolean = false,
    val autoClearModemSms: Boolean = false,
    val preferredDataMode: Int = DjiUsbNetMode.RNDIS.code,
)

data class ActiveCallUi(
    val phase: CallPhase = CallPhase.IDLE,
    val phone: String = "",
    val incoming: Boolean = false,
    val startedAtMs: Long = 0L,
    val answeredAtMs: Long = 0L,
    val muted: Boolean = false,
    val held: Boolean = false,
    val speaker: Boolean = false,
    val audioAvailable: Boolean = false,
    val statusHint: String = "",
)

/**
 * Platform-agnostic hardware transport contracts.
 * Android implements these with UsbManager / VpnService / AudioTrack;
 * future iOS ports can map them to ExternalAccessory/libusb, NEPacketTunnelProvider, and AVAudioEngine.
 */
interface ModemAtTransport {
    fun isOpen(): Boolean
    suspend fun sendCommand(command: String, timeoutMs: Long = 2500L): String
}

interface DataTunnelController {
    val tunnelState: DataTunnelState
    fun startTunnel(apn: String)
    fun stopTunnel()
}

interface VoiceAudioBridge {
    fun isAudioSupported(): Boolean
    fun startAudio(): Boolean
    fun stopAudio()
    fun setMuted(muted: Boolean)
}
