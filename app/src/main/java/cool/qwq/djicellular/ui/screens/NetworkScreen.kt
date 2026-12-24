package cool.qwq.djicellular.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cool.qwq.djicellular.DjiAppViewModel
import cool.qwq.djicellular.core.DataTunnelState
import cool.qwq.djicellular.core.DjiAtParser
import cool.qwq.djicellular.core.DjiUsbNetMode
import cool.qwq.djicellular.ui.components.ApplePillSwitch
import cool.qwq.djicellular.ui.components.GlassPillButton
import cool.qwq.djicellular.ui.components.GroupedCard
import cool.qwq.djicellular.ui.components.HairlineDivider
import cool.qwq.djicellular.ui.components.SectionLabel
import cool.qwq.djicellular.ui.components.StatusBadge
import kotlinx.coroutines.launch

@Composable
fun NetworkScreen(
    vm: DjiAppViewModel,
    isTablet: Boolean,
    onRequestStartVpn: () -> Unit,
    onRequestStopVpn: () -> Unit,
) {
    val telemetry by vm.telemetry.collectAsState()
    val settings by vm.settings.collectAsState()
    val vpnState by vm.vpnState.collectAsState()
    val vpnDetail by vm.vpnDetail.collectAsState()
    val scope = rememberCoroutineScope()

    var pendingMode by remember { mutableStateOf<DjiUsbNetMode?>(null) }
    var apnDraft by rememberSaveable(telemetry.apn) { mutableStateOf(telemetry.apn.ifBlank { settings.manualApn }) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = if (isTablet) 28.dp else 16.dp, vertical = 10.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Column(
            modifier = Modifier
                .widthIn(max = 600.dp)
                .fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text("网络与 USB 模式", fontSize = 26.sp, fontWeight = FontWeight.Bold)

            SectionLabel(
                title = "DJI 4G 信号与基带",
                trailing = {
                    TextButton(onClick = { scope.launch { vm.refreshTelemetryAndSms() } }) { Text("刷新") }
                },
            )
            GroupedCard {
                NetInfoRow("运营商", telemetry.carrier.ifBlank { "—" })
                HairlineDivider()
                NetInfoRow("频段 / 小区", listOfNotNull(telemetry.band.ifBlank { null }, telemetry.cellId.ifBlank { null }).joinToString(" · ").ifBlank { "—" })
                HairlineDivider()
                NetInfoRow("RSRP / SINR", "${telemetry.rsrp?.let { "$it dBm" } ?: "—"} / ${telemetry.sinr?.let { "$it dB" } ?: "—"}")
                HairlineDivider()
                NetInfoRow("CSQ 信号", telemetry.csq?.toString() ?: "—")
                HairlineDivider()
                NetInfoRow("型号 / 固件", listOfNotNull(telemetry.model.ifBlank { null }, telemetry.firmware.ifBlank { null }).joinToString(" · ").ifBlank { "—" })
                HairlineDivider()
                NetInfoRow("IMEI", if (settings.privacyMask) DjiAtParser.maskId(telemetry.imei).ifBlank { "—" } else telemetry.imei.ifBlank { "—" })
                HairlineDivider()
                NetInfoRow("ICCID", if (settings.privacyMask) DjiAtParser.maskId(telemetry.iccid).ifBlank { "—" } else telemetry.iccid.ifBlank { "—" })
            }

            SectionLabel(
                title = "手机上网（免刷固件 / 免 root）",
                trailing = {
                    StatusBadge(
                        text = if (vpnState == DataTunnelState.CONNECTED) "已连接" else "未连接",
                        positive = vpnState == DataTunnelState.CONNECTED,
                    )
                },
            )
            GroupedCard {
                Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(vpnDetail, fontSize = 12.5.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        GlassPillButton(
                            text = "开启 4G 数据隧道",
                            onClick = onRequestStartVpn,
                            enabled = vpnState != DataTunnelState.CONNECTED,
                            containerColor = MaterialTheme.colorScheme.primary,
                            contentColor = Color.White,
                            modifier = Modifier.weight(1f),
                        )
                        GlassPillButton(
                            text = "断开",
                            onClick = onRequestStopVpn,
                            enabled = vpnState != DataTunnelState.STOPPED,
                            containerColor = MaterialTheme.colorScheme.surface,
                            contentColor = MaterialTheme.colorScheme.onSurface,
                            modifier = Modifier.weight(1f),
                        )
                    }
                }
                HairlineDivider()
                NetSwitchRow("4G 射频总开关", telemetry.radioEnabled) { vm.setRadioEnabled(it) }
                HairlineDivider()
                NetSwitchRow("APN 接入点自适应", settings.autoApn) { on ->
                    if (on) vm.applyAutoApn() else vm.updateSettings { it.copy(autoApn = false) }
                }
                if (!settings.autoApn) {
                    HairlineDivider()
                    Row(
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        OutlinedTextField(
                            value = apnDraft,
                            onValueChange = { apnDraft = it },
                            placeholder = { Text("cmnet / 3gnet / ctnet") },
                            singleLine = true,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.weight(1f),
                        )
                        GlassPillButton(
                            text = "应用",
                            onClick = { vm.applyApn(apnDraft) },
                            containerColor = MaterialTheme.colorScheme.primary,
                            contentColor = Color.White,
                        )
                    }
                } else {
                    HairlineDivider()
                    NetInfoRow("当前生效 APN", telemetry.apn.ifBlank { "—" })
                }
            }

            SectionLabel(title = "USB 工作模式（AT+QCFG=\"usbnet\"）")
            GroupedCard {
                DjiUsbNetMode.entries.forEachIndexed { idx, mode ->
                    if (idx > 0) HairlineDivider()
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { pendingMode = mode }
                            .padding(horizontal = 10.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        RadioButton(
                            selected = telemetry.usbNetMode == mode,
                            onClick = { pendingMode = mode },
                        )
                        Column(modifier = Modifier.weight(1f)) {
                            Text(mode.title, fontSize = 14.sp, fontWeight = FontWeight.Medium)
                            Text(mode.summary, fontSize = 11.5.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
        }
    }

    pendingMode?.let { target ->
        AlertDialog(
            onDismissRequest = { pendingMode = null },
            title = { Text("切换为 ${target.title}？") },
            text = { Text("将发送 AT+QCFG=\"usbnet\",${target.code} 并写入模块 NVRAM。模块会在数秒内断开并重新枚举 USB。") },
            confirmButton = {
                TextButton(onClick = {
                    vm.switchUsbNetMode(target)
                    pendingMode = null
                }) { Text("确认切换") }
            },
            dismissButton = {
                TextButton(onClick = { pendingMode = null }) { Text("取消") }
            },
        )
    }
}

@Composable
private fun NetInfoRow(label: String, value: String) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 12.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, fontSize = 14.sp, color = MaterialTheme.colorScheme.onSurface)
        Text(value, fontSize = 13.5.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun NetSwitchRow(title: String, checked: Boolean, onCheckedChange: (Boolean) -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(title, fontSize = 14.5.sp, fontWeight = FontWeight.Normal)
        ApplePillSwitch(checked = checked, onCheckedChange = onCheckedChange)
    }
}
