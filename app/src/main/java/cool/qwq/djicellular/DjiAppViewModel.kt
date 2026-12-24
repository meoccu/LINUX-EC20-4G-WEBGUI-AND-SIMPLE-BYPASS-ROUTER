package cool.qwq.djicellular

import android.app.Application
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import cool.qwq.djicellular.core.ActiveCallUi
import cool.qwq.djicellular.core.AppSettings
import cool.qwq.djicellular.core.BlacklistEntry
import cool.qwq.djicellular.core.CallRecord
import cool.qwq.djicellular.core.ConnectionState
import cool.qwq.djicellular.core.DjiAtParser
import cool.qwq.djicellular.core.DjiConstants
import cool.qwq.djicellular.core.DjiUsbNetMode
import cool.qwq.djicellular.core.LogEntry
import cool.qwq.djicellular.core.ModemTelemetry
import cool.qwq.djicellular.core.SmsRecord
import cool.qwq.djicellular.sms.PduCodec
import cool.qwq.djicellular.usb.DjiUsbManager
import cool.qwq.djicellular.voice.DjiVoiceController
import cool.qwq.djicellular.voice.NoopAudioBridge
import cool.qwq.djicellular.vpn.DjiVpnService
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

class DjiAppViewModel(app: Application) : AndroidViewModel(app) {

    private val db = (app as DjiCellularApp).database

    private val _logs = MutableStateFlow<List<LogEntry>>(emptyList())
    val logs: StateFlow<List<LogEntry>> = _logs

    private val _telemetry = MutableStateFlow(ModemTelemetry())
    val telemetry: StateFlow<ModemTelemetry> = _telemetry

    private val _smsList = MutableStateFlow<List<SmsRecord>>(db.listSms())
    val smsList: StateFlow<List<SmsRecord>> = _smsList

    private val _calls = MutableStateFlow<List<CallRecord>>(db.listCalls())
    val calls: StateFlow<List<CallRecord>> = _calls

    private val _blacklist = MutableStateFlow<List<BlacklistEntry>>(db.listBlacklist())
    val blacklist: StateFlow<List<BlacklistEntry>> = _blacklist

    private val _settings = MutableStateFlow(db.loadSettings())
    val settings: StateFlow<AppSettings> = _settings

    private val _toast = MutableStateFlow<String?>(null)
    val toast: StateFlow<String?> = _toast

    private val _lastAtReply = MutableStateFlow("")
    val lastAtReply: StateFlow<String> = _lastAtReply

    private val _otpSeenAtMs = MutableStateFlow<Map<Long, Long>>(emptyMap())

    val vpnState = DjiVpnService.tunnelState
    val vpnDetail = DjiVpnService.tunnelDetail

    val usbManager: DjiUsbManager = DjiUsbManager(
        context = app.applicationContext,
        scope = viewModelScope,
        onLog = ::appendLog,
        onIdentityReady = { vid, pid, hasAudio, _, ifaceInfo ->
            _telemetry.update {
                it.copy(
                    vidPid = "%04x:%04x".format(vid, pid),
                    usbAudioPresent = hasAudio,
                    interfaceInfo = ifaceInfo,
                    updatedAtMs = System.currentTimeMillis(),
                )
            }
            startPolling()
            viewModelScope.launch {
                val audioReady = voiceController.probeVoiceCapability()
                _telemetry.update { it.copy(voiceCommandSupported = audioReady) }
                refreshTelemetryAndSms()
            }
        },
    )

    val voiceController: DjiVoiceController = DjiVoiceController(
        transport = usbManager,
        audioBridge = NoopAudioBridge { usbManager.hasAudioInterface() },
        onCallFinished = { phone, dir, dur, note ->
            db.insertCall(phone, dir, dur, note)
            _calls.value = db.listCalls()
        },
    )

    val connectionState: StateFlow<ConnectionState> = usbManager.connectionState
    val statusText: StateFlow<String> = usbManager.statusText
    val activeCall: StateFlow<ActiveCallUi> = voiceController.callState

    private var pollJob: Job? = null

    init {
        usbManager.register()
        viewModelScope.launch {
            while (true) {
                pruneExpiredOtpRadar()
                delay(1000L)
            }
        }
    }

    fun onUsbIntentCheck() {
        usbManager.scanAndConnect()
    }

    fun showToast(msg: String) {
        _toast.value = msg
    }

    fun clearToast() {
        _toast.value = null
    }

    private fun appendLog(level: String, message: String) {
        val entry = LogEntry(System.currentTimeMillis(), level, message)
        _logs.update { (it + entry).takeLast(200) }
    }

    fun clearLogs() {
        _logs.value = emptyList()
    }

    private fun startPolling() {
        pollJob?.cancel()
        pollJob = viewModelScope.launch {
            while (usbManager.isOpen()) {
                refreshTelemetryAndSms()
                voiceController.pollCallState()
                delay(5000L)
            }
        }
    }

    fun rescanUsb() {
        usbManager.scanAndConnect()
        if (usbManager.isOpen()) {
            viewModelScope.launch { refreshTelemetryAndSms() }
        }
    }

    suspend fun refreshTelemetryAndSms() {
        if (!usbManager.isOpen()) {
            _telemetry.update { it.copy(csq = null, bars = null, rsrp = null, sinr = null, band = "", carrier = "") }
            return
        }
        val ati = usbManager.sendCommand("ATI", 1500L)
        val (model, fw) = DjiAtParser.parseModelAndFirmware(ati, if (DjiAtParser.hasError(ati)) usbManager.sendCommand("AT+CGMR", 1500L) else "")
        val cpin = DjiAtParser.parseCpinReady(usbManager.sendCommand("AT+CPIN?", 1500L))
        val (csq, rsrpEst, bars) = DjiAtParser.parseCsq(usbManager.sendCommand("AT+CSQ", 1500L))
        val cell = DjiAtParser.parseServingCell(usbManager.sendCommand("AT+QENG=\"servingcell\"", 1800L))
        val qnwBand = if (cell?.band.isNullOrBlank()) DjiAtParser.parseQnwinfoBand(usbManager.sendCommand("AT+QNWINFO", 1500L)) else ""
        val carrier = DjiAtParser.parseCarrier(usbManager.sendCommand("AT+COPS?", 1500L))
        val imei = DjiAtParser.parseImei(usbManager.sendCommand("AT+CGSN", 1500L))
        val iccid = if (cpin == true) DjiAtParser.parseIccid(usbManager.sendCommand("AT+QCCID", 1500L)) else ""
        val apn = DjiAtParser.parseApn(usbManager.sendCommand("AT+CGDCONT?", 1500L))
        val usbMode = DjiAtParser.parseUsbNetMode(usbManager.sendCommand("AT+QCFG=\"usbnet\"", 1500L))
        val cfunResp = usbManager.sendCommand("AT+CFUN?", 1500L)
        val radioOn = !cfunResp.contains("+CFUN: 4") && !cfunResp.contains("+CFUN: 0")
        val cgattResp = usbManager.sendCommand("AT+CGATT?", 1500L)
        val dataAttached = when {
            cgattResp.contains("+CGATT: 1") -> true
            cgattResp.contains("+CGATT: 0") -> false
            else -> null
        }

        _telemetry.update {
            it.copy(
                model = model.ifBlank { it.model },
                firmware = fw.ifBlank { it.firmware },
                imei = imei.ifBlank { it.imei },
                iccid = iccid.ifBlank { it.iccid },
                carrier = carrier.ifBlank { if (cpin == false) "未插卡" else "" },
                simInserted = cpin,
                csq = csq,
                bars = bars,
                rsrp = cell?.rsrp ?: rsrpEst,
                rsrq = cell?.rsrq,
                sinr = cell?.sinr,
                band = cell?.band?.ifBlank { qnwBand } ?: qnwBand,
                cellId = cell?.cellId.orEmpty(),
                apn = apn,
                usbNetMode = usbMode,
                radioEnabled = radioOn,
                dataAttached = dataAttached,
                updatedAtMs = System.currentTimeMillis(),
            )
        }

        // Poll inbound SMS in PDU mode (supports Chinese UCS-2 + multipart)
        if (cpin == true) {
            pollInboundSms()
        }
    }

    private suspend fun pollInboundSms() {
        val cmgf = usbManager.sendCommand("AT+CMGF=0", 1500L)
        if (!DjiAtParser.hasOk(cmgf)) return
        val raw = usbManager.sendCommand("AT+CMGL=0", 2500L)
        val items = DjiAtParser.parseCmglPdu(raw)
        if (items.isEmpty()) return

        for (item in items) {
            val decoded = PduCodec.decodeDeliverPdu(item.hexPdu) ?: continue
            if (db.matchesBlacklist(decoded.sender, isCall = false)) {
                appendLog("WARN", "黑名单已拦截短信: ${decoded.sender}")
            } else {
                val id = db.insertSms(decoded.sender, decoded.body, incoming = true, ts = decoded.timestampMs)
                if (id > 0L) {
                    _otpSeenAtMs.update { it + (id to System.currentTimeMillis()) }
                }
            }
            if (_settings.value.autoClearModemSms && item.index >= 0) {
                usbManager.sendCommand("AT+CMGD=${item.index}", 1500L)
            }
        }
        _smsList.value = db.listSms()
    }

    fun sendSms(phone: String, text: String, onDone: (Boolean) -> Unit) {
        val target = phone.trim()
        val body = text.trim()
        if (target.isEmpty() || body.isEmpty()) {
            showToast("请填写号码与短信内容")
            onDone(false)
            return
        }
        if (!usbManager.isOpen()) {
            showToast("DJI 4G 模块未连接")
            onDone(false)
            return
        }
        viewModelScope.launch {
            val modeOk = usbManager.sendCommand("AT+CMGF=0", 1500L)
            if (!DjiAtParser.hasOk(modeOk)) {
                showToast("切换 PDU 模式失败")
                onDone(false)
                return@launch
            }
            val (pdu, tpduLen) = PduCodec.encodeSubmitPdu(target, body)
            val prompt = usbManager.sendCommand("AT+CMGS=$tpduLen", 2500L)
            if (!prompt.contains(">")) {
                showToast("模组未接受短信发送请求")
                onDone(false)
                return@launch
            }
            val res = usbManager.sendCommand("$pdu\u001a", 8000L)
            if (!DjiAtParser.hasOk(res)) {
                showToast("短信发送失败: ${res.take(40)}")
                onDone(false)
                return@launch
            }
            db.insertSms(target, body, incoming = false, status = "submitted")
            _smsList.value = db.listSms()
            showToast("短信已提交")
            onDone(true)
        }
    }

    fun dismissOtp(id: Long) {
        db.dismissOtpRadar(id)
        _otpSeenAtMs.update { it - id }
        _smsList.value = db.listSms()
    }

    private fun pruneExpiredOtpRadar() {
        val now = System.currentTimeMillis()
        val activeOtps = _smsList.value.filter { it.otpCode != null && !it.radarDismissed }
        val seen = _otpSeenAtMs.value.toMutableMap()
        var changed = false
        for (sms in activeOtps) {
            val firstSeen = seen.getOrPut(sms.id) { now }
            if (now - firstSeen >= DjiConstants.OTP_RADAR_TTL_SECONDS * 1000L) {
                db.dismissOtpRadar(sms.id)
                seen.remove(sms.id)
                changed = true
            }
        }
        _otpSeenAtMs.value = seen
        if (changed) _smsList.value = db.listSms()
    }

    fun markThreadRead(phone: String) {
        db.markThreadRead(phone)
        _smsList.value = db.listSms()
    }

    fun deleteSmsThreads(phones: Collection<String>) {
        db.deleteSmsByPhones(phones)
        _smsList.value = db.listSms()
    }

    fun deleteCalls(ids: Collection<Long>) {
        db.deleteCalls(ids)
        _calls.value = db.listCalls()
    }

    fun dial(phone: String) {
        viewModelScope.launch {
            voiceController.dial(phone).onFailure { showToast(it.message ?: "拨号失败") }
        }
    }

    fun answerCall() {
        viewModelScope.launch {
            voiceController.answer().onFailure { showToast(it.message ?: "接听失败") }
        }
    }

    fun hangupCall() {
        viewModelScope.launch { voiceController.hangup() }
    }

    fun toggleMute() {
        viewModelScope.launch {
            voiceController.toggleMute().onFailure { showToast(it.message ?: "静音失败") }
        }
    }

    fun toggleHold() {
        viewModelScope.launch {
            voiceController.toggleHold().onFailure { showToast(it.message ?: "保持失败") }
        }
    }

    fun sendDtmf(ch: Char) {
        viewModelScope.launch {
            voiceController.sendDtmf(ch).onFailure { showToast(it.message ?: "按键发送失败") }
        }
    }

    fun switchUsbNetMode(mode: DjiUsbNetMode) {
        if (!usbManager.isOpen()) {
            showToast("DJI 4G 模块未连接")
            return
        }
        viewModelScope.launch {
            val resp = usbManager.sendCommand("AT+QCFG=\"usbnet\",${mode.code}", 3500L)
            if (DjiAtParser.hasOk(resp)) {
                _telemetry.update { it.copy(usbNetMode = mode) }
                updateSettings { it.copy(preferredDataMode = mode.code) }
                showToast("已写入 ${mode.title}，模块将自动重新枚举")
            } else {
                showToast("模式切换失败: $resp")
            }
        }
    }

    fun setRadioEnabled(enabled: Boolean) {
        if (!usbManager.isOpen()) {
            showToast("DJI 4G 模块未连接")
            return
        }
        viewModelScope.launch {
            val resp = usbManager.sendCommand(if (enabled) "AT+CFUN=1" else "AT+CFUN=4", 2500L)
            if (DjiAtParser.hasOk(resp)) {
                _telemetry.update { it.copy(radioEnabled = enabled) }
                showToast(if (enabled) "射频已开启" else "已进入飞行模式")
            } else {
                showToast("射频开关指令未获确认")
            }
        }
    }

    fun applyApn(apn: String) {
        val clean = apn.trim()
        if (!clean.matches(Regex("^[A-Za-z0-9._-]+$"))) {
            showToast("APN 格式无效")
            return
        }
        if (!usbManager.isOpen()) {
            showToast("DJI 4G 模块未连接")
            return
        }
        viewModelScope.launch {
            val resp = usbManager.sendCommand("AT+CGDCONT=1,\"IP\",\"$clean\"", 2500L)
            if (DjiAtParser.hasOk(resp)) {
                updateSettings { it.copy(autoApn = false, manualApn = clean) }
                _telemetry.update { it.copy(apn = clean) }
                showToast("APN 已应用: $clean")
            } else {
                showToast("APN 下发失败")
            }
        }
    }

    fun applyAutoApn() {
        val t = _telemetry.value
        val apn = DjiAtParser.resolveAutoApn(t.carrier, t.iccid)
        if (!usbManager.isOpen()) {
            updateSettings { it.copy(autoApn = true) }
            showToast("已开启自适应 APN（连接模组后生效）")
            return
        }
        viewModelScope.launch {
            val resp = usbManager.sendCommand("AT+CGDCONT=1,\"IP\",\"$apn\"", 2500L)
            if (DjiAtParser.hasOk(resp)) {
                updateSettings { it.copy(autoApn = true) }
                _telemetry.update { it.copy(apn = apn) }
                showToast("已自适应 APN: $apn")
            } else {
                showToast("自适应 APN 下发失败")
            }
        }
    }

    fun launchVpnServiceNow(context: Context) {
        val modeCode = _telemetry.value.usbNetMode?.code ?: -1
        val intent = Intent(context, DjiVpnService::class.java).apply {
            action = DjiVpnService.ACTION_START
            putExtra(DjiVpnService.EXTRA_USBNET_MODE, modeCode)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            context.startForegroundService(intent)
        } else {
            context.startService(intent)
        }
    }

    fun sendRawAt(cmd: String) {
        val clean = cmd.trim()
        if (clean.isEmpty()) return
        if (!usbManager.isOpen()) {
            showToast("DJI 4G 模块未连接")
            return
        }
        viewModelScope.launch {
            val resp = usbManager.sendCommand(clean, 3000L)
            _lastAtReply.value = "$clean\n$resp"
        }
    }

    fun rebootModem() {
        if (!usbManager.isOpen()) {
            showToast("DJI 4G 模块未连接")
            return
        }
        viewModelScope.launch {
            val resp = usbManager.sendCommand("AT+CFUN=1,1", 3000L)
            showToast(if (DjiAtParser.hasOk(resp)) "模组重启中，请等待重新枚举" else "重启指令未获确认")
        }
    }

    fun addBlacklist(pattern: String, label: String, blockCalls: Boolean, blockSms: Boolean) {
        if (pattern.isBlank()) return
        db.addBlacklist(pattern, label, blockCalls, blockSms)
        _blacklist.value = db.listBlacklist()
    }

    fun deleteBlacklist(id: Long) {
        db.deleteBlacklist(id)
        _blacklist.value = db.listBlacklist()
    }

    fun updateSettings(transform: (AppSettings) -> AppSettings) {
        val next = transform(_settings.value)
        db.saveSettings(next)
        _settings.value = next
    }

    fun exportBackupJson(): String = db.exportBackupJson()

    override fun onCleared() {
        pollJob?.cancel()
        usbManager.unregister()
        super.onCleared()
    }
}
