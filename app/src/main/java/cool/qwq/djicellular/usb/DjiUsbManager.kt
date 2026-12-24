package cool.qwq.djicellular.usb

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbConstants
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbDeviceConnection
import android.hardware.usb.UsbEndpoint
import android.hardware.usb.UsbInterface
import android.hardware.usb.UsbManager
import android.os.Build
import cool.qwq.djicellular.core.ConnectionState
import cool.qwq.djicellular.core.DjiAtParser
import cool.qwq.djicellular.core.DjiConstants
import cool.qwq.djicellular.core.ModemAtTransport
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.nio.charset.StandardCharsets

/**
 * Android UsbHost driver strictly dedicated to DJI 4G cellular modules (2ca3:4006 / QDC507).
 * Rejects standard Quectel EC20/EC25/EC21 modules explicitly.
 */
class DjiUsbManager(
    private val context: Context,
    private val scope: CoroutineScope,
    private val onLog: (level: String, message: String) -> Unit,
    private val onIdentityReady: (vendorId: Int, productId: Int, hasUsbAudio: Boolean, hasDataIface: Boolean, ifaceInfo: String) -> Unit,
) : ModemAtTransport {

    companion object {
        private const val ACTION_USB_PERMISSION = "cool.qwq.djicellular.USB_PERMISSION"
    }

    private val usbManager = context.getSystemService(Context.USB_SERVICE) as UsbManager
    private val ioMutex = Mutex()

    private val _connectionState = MutableStateFlow(ConnectionState.DISCONNECTED)
    val connectionState: StateFlow<ConnectionState> = _connectionState

    private val _statusText = MutableStateFlow("未检测到 DJI 4G 模块")
    val statusText: StateFlow<String> = _statusText

    @Volatile
    private var device: UsbDevice? = null

    @Volatile
    private var connection: UsbDeviceConnection? = null

    @Volatile
    private var atInterface: UsbInterface? = null

    @Volatile
    private var epOut: UsbEndpoint? = null

    @Volatile
    private var epIn: UsbEndpoint? = null

    @Volatile
    private var hasUsbAudioClass: Boolean = false

    @Volatile
    private var hasUsbNetClass: Boolean = false

    private var registered = false

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(ctx: Context, intent: Intent) {
            when (intent.action) {
                ACTION_USB_PERMISSION -> {
                    val dev = getParcelableDevice(intent)
                    val granted = intent.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false)
                    if (dev != null && granted) {
                        onLog("INFO", "已获得 USB 访问权限，正在探测 DJI 4G 接口...")
                        scope.launch { openAndProbe(dev) }
                    } else {
                        _connectionState.value = ConnectionState.ERROR
                        _statusText.value = "用户拒绝了 USB 权限"
                        onLog("WARN", "USB 权限被拒绝")
                    }
                }
                UsbManager.ACTION_USB_DEVICE_ATTACHED -> {
                    val dev = getParcelableDevice(intent)
                    if (dev != null && isCandidateDevice(dev)) {
                        onLog("INFO", "检测到 USB 设备接入: ${formatVidPid(dev)}")
                        scanAndConnect()
                    }
                }
                UsbManager.ACTION_USB_DEVICE_DETACHED -> {
                    val dev = getParcelableDevice(intent)
                    if (dev != null && dev.deviceId == device?.deviceId) {
                        onLog("WARN", "DJI 4G 模块已拔出或正在重新枚举")
                        close()
                    }
                }
            }
        }
    }

    fun register() {
        if (registered) return
        val filter = IntentFilter().apply {
            addAction(ACTION_USB_PERMISSION)
            addAction(UsbManager.ACTION_USB_DEVICE_ATTACHED)
            addAction(UsbManager.ACTION_USB_DEVICE_DETACHED)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            context.registerReceiver(receiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            context.registerReceiver(receiver, filter)
        }
        registered = true
        scanAndConnect()
    }

    fun unregister() {
        if (registered) {
            try {
                context.unregisterReceiver(receiver)
            } catch (_: IllegalArgumentException) {
            }
            registered = false
        }
        close()
    }

    override fun isOpen(): Boolean = connection != null && epOut != null && epIn != null

    fun currentDevice(): UsbDevice? = device

    fun currentConnection(): UsbDeviceConnection? = connection

    fun hasAudioInterface(): Boolean = hasUsbAudioClass

    fun hasNetworkInterface(): Boolean = hasUsbNetClass

    fun scanAndConnect() {
        val candidate = usbManager.deviceList.values.firstOrNull { isCandidateDevice(it) }
        if (candidate == null) {
            if (!isOpen()) {
                _connectionState.value = ConnectionState.DISCONNECTED
                _statusText.value = "未检测到 DJI 4G 模块 (2ca3:4006)"
            }
            return
        }
        if (!usbManager.hasPermission(candidate)) {
            _connectionState.value = ConnectionState.AWAITING_PERMISSION
            _statusText.value = "等待授予 USB 权限..."
            val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE
            } else {
                PendingIntent.FLAG_UPDATE_CURRENT
            }
            val pending = PendingIntent.getBroadcast(context, 0, Intent(ACTION_USB_PERMISSION).setPackage(context.packageName), flags)
            usbManager.requestPermission(candidate, pending)
            return
        }
        scope.launch { openAndProbe(candidate) }
    }

    private fun isCandidateDevice(dev: UsbDevice): Boolean {
        val vid = dev.vendorId
        val pid = dev.productId
        val pName = dev.productName.orEmpty().lowercase()
        if (DjiConstants.REJECTED_NON_DJI_MARKERS.any { pName.contains(it) }) {
            return false
        }
        return vid == DjiConstants.DJI_VENDOR_ID ||
            (vid == DjiConstants.SWITCHED_VENDOR_ID && pid == DjiConstants.SWITCHED_PRODUCT_ID)
    }

    private suspend fun openAndProbe(target: UsbDevice) = withContext(Dispatchers.IO) {
        close()
        _connectionState.value = ConnectionState.PROBING
        _statusText.value = "正在探测 AT 接口..."

        val conn = usbManager.openDevice(target)
        if (conn == null) {
            _connectionState.value = ConnectionState.ERROR
            _statusText.value = "无法打开 USB 设备连接"
            onLog("ERR", "UsbManager.openDevice 返回空值")
            return@withContext
        }

        // Inspect descriptor classes for honest capability reporting (UAC audio vs CDC/RNDIS data)
        var foundAudio = false
        var foundNet = false
        val candidates = mutableListOf<UsbInterface>()
        for (i in 0 until target.interfaceCount) {
            val intf = target.getInterface(i)
            when (intf.interfaceClass) {
                UsbConstants.USB_CLASS_AUDIO -> foundAudio = true
                UsbConstants.USB_CLASS_COMM,
                UsbConstants.USB_CLASS_WIRELESS_CONTROLLER,
                -> foundNet = true
                UsbConstants.USB_CLASS_VENDOR_SPEC,
                UsbConstants.USB_CLASS_CDC_DATA,
                -> candidates.add(intf)
            }
        }
        hasUsbAudioClass = foundAudio
        hasUsbNetClass = foundNet

        // Prefer interface 3 first, then interface 0, then remaining vendor/CDC bulk interfaces
        val ordered = candidates.sortedWith(
            compareBy(
                {
                    when (it.id) {
                        3 -> 0
                        0 -> 1
                        else -> 2
                    }
                },
                { it.id },
            ),
        )

        var chosenIntf: UsbInterface? = null
        var chosenOut: UsbEndpoint? = null
        var chosenIn: UsbEndpoint? = null

        for (intf in ordered) {
            var outEp: UsbEndpoint? = null
            var inEp: UsbEndpoint? = null
            for (j in 0 until intf.endpointCount) {
                val ep = intf.getEndpoint(j)
                if (ep.type == UsbConstants.USB_ENDPOINT_XFER_BULK) {
                    if (ep.direction == UsbConstants.USB_DIR_OUT && outEp == null) outEp = ep
                    if (ep.direction == UsbConstants.USB_DIR_IN && inEp == null) inEp = ep
                }
            }
            if (outEp == null || inEp == null) continue
            if (!conn.claimInterface(intf, true)) continue

            // Probe with AT\r\n -> OK
            val ok = probeAtEndpoint(conn, outEp, inEp)
            if (ok) {
                chosenIntf = intf
                chosenOut = outEp
                chosenIn = inEp
                break
            }
            conn.releaseInterface(intf)
        }

        if (chosenIntf == null || chosenOut == null || chosenIn == null) {
            conn.close()
            _connectionState.value = ConnectionState.ERROR
            _statusText.value = "未找到可用 AT 接口（共 ${target.interfaceCount} 个接口）"
            onLog("ERR", "探测 ${formatVidPid(target)} 所有接口均未响应 AT")
            return@withContext
        }

        device = target
        connection = conn
        atInterface = chosenIntf
        epOut = chosenOut
        epIn = chosenIn

        // Verify hardware identity strictly belongs to DJI 4G (reject plain EC20/EC25/EC21!)
        val ati = sendCommand("ATI", 1500L)
        val (model, fw) = DjiAtParser.parseModelAndFirmware(ati)
        if (!DjiAtParser.isAllowedDjiDevice(target.vendorId, target.productId, target.productName.orEmpty(), model, fw)) {
            onLog("ERR", "已拒绝非 DJI 模组 (${formatVidPid(target)} $model $fw)：此分支仅支持 DJI 4G")
            close()
            _connectionState.value = ConnectionState.REJECTED_NON_DJI
            _statusText.value = "此分支仅支持 DJI 4G 模块（已拒绝 ${model.ifBlank { formatVidPid(target) }}）"
            return@withContext
        }

        val ifaceInfo = "if${chosenIntf.id} OUT=0x%02X IN=0x%02X".format(chosenOut.address, chosenIn.address)
        _connectionState.value = ConnectionState.CONNECTED
        _statusText.value = "已连接 ${model.ifBlank { "DJI 4G" }}"
        onLog("INFO", "已连接 DJI 4G: ${formatVidPid(target)} · $ifaceInfo · UAC=${if (foundAudio) "有" else "无"}")
        onIdentityReady(target.vendorId, target.productId, foundAudio, foundNet, ifaceInfo)
    }

    private fun probeAtEndpoint(conn: UsbDeviceConnection, outEp: UsbEndpoint, inEp: UsbEndpoint): Boolean {
        val cmd = "AT\r\n".toByteArray(StandardCharsets.US_ASCII)
        val written = conn.bulkTransfer(outEp, cmd, cmd.size, 800)
        if (written <= 0) return false
        val buf = ByteArray(512)
        val sb = StringBuilder()
        val deadline = System.currentTimeMillis() + 900L
        while (System.currentTimeMillis() < deadline) {
            val n = conn.bulkTransfer(inEp, buf, buf.size, 250)
            if (n > 0) {
                sb.append(String(buf, 0, n, StandardCharsets.UTF_8))
                if (DjiAtParser.hasOk(sb.toString())) return true
            }
        }
        return false
    }

    override suspend fun sendCommand(command: String, timeoutMs: Long): String = ioMutex.withLock {
        withContext(Dispatchers.IO) {
            val conn = connection
            val outEp = epOut
            val inEp = epIn
            if (conn == null || outEp == null || inEp == null) {
                return@withContext "ERROR: DISCONNECTED"
            }
            val payload = if (command.endsWith("\r\n") || command.endsWith("\u001a")) {
                command.toByteArray(StandardCharsets.UTF_8)
            } else {
                "$command\r\n".toByteArray(StandardCharsets.UTF_8)
            }
            onLog("TX", command.trim().replace("\u001a", "<CTRL+Z>"))
            val sent = conn.bulkTransfer(outEp, payload, payload.size, timeoutMs.toInt().coerceAtLeast(500))
            if (sent < 0) {
                return@withContext "ERROR: BULK_WRITE_FAILED"
            }
            val buf = ByteArray(1024)
            val sb = StringBuilder()
            val deadline = System.currentTimeMillis() + timeoutMs
            while (System.currentTimeMillis() < deadline) {
                val n = conn.bulkTransfer(inEp, buf, buf.size, 250)
                if (n > 0) {
                    sb.append(String(buf, 0, n, StandardCharsets.UTF_8))
                    val text = sb.toString()
                    if (DjiAtParser.hasOk(text) || DjiAtParser.hasError(text) || text.contains(">")) {
                        val trimmed = text.trim()
                        onLog("RX", trimmed.replace("\r", " ").replace("\n", " | ").take(240))
                        return@withContext trimmed
                    }
                }
            }
            val partial = sb.toString().trim()
            if (partial.isNotEmpty()) {
                onLog("RX", partial.take(240))
                partial
            } else {
                onLog("WARN", "AT 超时: ${command.trim()}")
                "ERROR: TIMEOUT"
            }
        }
    }

    fun close() {
        val conn = connection
        val intf = atInterface
        connection = null
        atInterface = null
        epOut = null
        epIn = null
        device = null
        hasUsbAudioClass = false
        hasUsbNetClass = false
        if (conn != null) {
            try {
                if (intf != null) conn.releaseInterface(intf)
                conn.close()
            } catch (_: Exception) {
            }
        }
        if (_connectionState.value == ConnectionState.CONNECTED || _connectionState.value == ConnectionState.PROBING) {
            _connectionState.value = ConnectionState.DISCONNECTED
            _statusText.value = "未检测到 DJI 4G 模块"
        }
    }

    private fun formatVidPid(dev: UsbDevice): String = "%04x:%04x".format(dev.vendorId, dev.productId)

    @Suppress("DEPRECATION")
    private fun getParcelableDevice(intent: Intent): UsbDevice? =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            intent.getParcelableExtra(UsbManager.EXTRA_DEVICE, UsbDevice::class.java)
        } else {
            intent.getParcelableExtra(UsbManager.EXTRA_DEVICE)
        }
}
