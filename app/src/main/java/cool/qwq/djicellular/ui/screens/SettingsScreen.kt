package cool.qwq.djicellular.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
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
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cool.qwq.djicellular.DjiAppViewModel
import cool.qwq.djicellular.ui.components.ApplePillSwitch
import cool.qwq.djicellular.ui.components.GlassPillButton
import cool.qwq.djicellular.ui.components.GroupedCard
import cool.qwq.djicellular.ui.components.HairlineDivider
import cool.qwq.djicellular.ui.components.SectionLabel
import cool.qwq.djicellular.ui.components.StatusBadge

private enum class SettingsPage(val title: String) {
    ROOT("设置"),
    HARDWARE("硬件设置"),
    SMS("短信与验证码"),
    PRIVACY("隐私与黑名单"),
    APPEARANCE("外观与数据"),
    TERMINAL("AT 终端与日志"),
    ABOUT("关于本机"),
}

@Composable
fun SettingsScreen(vm: DjiAppViewModel, isTablet: Boolean) {
    var page by rememberSaveable { mutableStateOf(SettingsPage.ROOT) }
    val settings by vm.settings.collectAsState()
    val telemetry by vm.telemetry.collectAsState()
    val blacklist by vm.blacklist.collectAsState()
    val logs by vm.logs.collectAsState()
    val lastAtReply by vm.lastAtReply.collectAsState()
    val clipboard = LocalClipboardManager.current

    val rootPane: @Composable () -> Unit = {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = if (isTablet) 28.dp else 16.dp, vertical = 10.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Column(
                modifier = Modifier.widthIn(max = 600.dp).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text("设置", fontSize = 26.sp, fontWeight = FontWeight.Bold)
                GroupedCard {
                    listOf(
                        SettingsPage.HARDWARE,
                        SettingsPage.SMS,
                        SettingsPage.PRIVACY,
                        SettingsPage.APPEARANCE,
                        SettingsPage.TERMINAL,
                        SettingsPage.ABOUT,
                    ).forEachIndexed { idx, target ->
                        if (idx > 0) HairlineDivider()
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { page = target }
                                .padding(horizontal = 16.dp, vertical = 14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(target.title, fontSize = 15.sp, fontWeight = FontWeight.Medium)
                            Icon(
                                Icons.AutoMirrored.Rounded.KeyboardArrowRight,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
            }
        }
    }

    val subPane: @Composable (SettingsPage) -> Unit = { cur ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = if (isTablet) 28.dp else 16.dp, vertical = 10.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Column(
                modifier = Modifier.widthIn(max = 600.dp).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                // Header matching main project subpage-nav (< 返回  标题  操作按钮)
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Row(
                        modifier = Modifier.clickable { page = SettingsPage.ROOT },
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(
                            Icons.AutoMirrored.Rounded.KeyboardArrowLeft,
                            contentDescription = "返回",
                            tint = MaterialTheme.colorScheme.primary,
                        )
                        Text("返回", fontSize = 15.sp, color = MaterialTheme.colorScheme.primary)
                    }
                    if (cur == SettingsPage.HARDWARE) {
                        GlassPillButton(
                            text = "重检",
                            onClick = { vm.rescanUsb() },
                            containerColor = MaterialTheme.colorScheme.primary,
                            contentColor = Color.White,
                        )
                    }
                }
                Text(cur.title, fontSize = 26.sp, fontWeight = FontWeight.Bold)

                when (cur) {
                    SettingsPage.HARDWARE -> {
                        SectionLabel("硬件外设探测状态")
                        GroupedCard {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                StatusBadge(text = if (telemetry.interfaceInfo.isNotBlank()) "DJI 4G" else "DJI 4G（未连接）", positive = telemetry.interfaceInfo.isNotBlank())
                                StatusBadge(text = if (telemetry.usbAudioPresent) "UAC 语音" else "UAC 语音（未检测到）", positive = telemetry.usbAudioPresent)
                            }
                            HairlineDivider()
                            Row(
                                modifier = Modifier.padding(14.dp),
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                GlassPillButton(
                                    text = "重新检测外设",
                                    onClick = { vm.rescanUsb() },
                                    containerColor = MaterialTheme.colorScheme.primary,
                                    contentColor = Color.White,
                                    modifier = Modifier.weight(1f),
                                )
                                GlassPillButton(
                                    text = "重启模组",
                                    onClick = { vm.rebootModem() },
                                    containerColor = MaterialTheme.colorScheme.surface,
                                    contentColor = MaterialTheme.colorScheme.onSurface,
                                    modifier = Modifier.weight(1f),
                                )
                            }
                        }

                        SectionLabel("DJI 4G 接口详情")
                        GroupedCard {
                            SettingsInfoRow("USB 接口", telemetry.interfaceInfo.ifBlank { "未连接" })
                            HairlineDivider()
                            SettingsInfoRow("VID:PID", telemetry.vidPid.ifBlank { "—" })
                            HairlineDivider()
                            SettingsInfoRow("语音通道", if (telemetry.voiceAudioReady) "支持双向音频" else "仅信令/数据/短信")
                        }
                    }
                    SettingsPage.SMS -> {
                        GroupedCard {
                            SettingsSwitchRow("置顶验证码雷达（30 秒退场）", settings.otpRadarEnabled) {
                                vm.updateSettings { s -> s.copy(otpRadarEnabled = it) }
                            }
                            HairlineDivider()
                            SettingsSwitchRow("入库后自动清理模块内旧短信", settings.autoClearModemSms) {
                                vm.updateSettings { s -> s.copy(autoClearModemSms = it) }
                            }
                        }
                    }
                    SettingsPage.PRIVACY -> {
                        var showAdd by remember { mutableStateOf(false) }
                        GroupedCard {
                            SettingsSwitchRow("全局隐私脱敏", settings.privacyMask) {
                                vm.updateSettings { s -> s.copy(privacyMask = it) }
                            }
                            HairlineDivider()
                            SettingsSwitchRow("拦截陌生来电", settings.blockUnknownCalls) {
                                vm.updateSettings { s -> s.copy(blockUnknownCalls = it) }
                            }
                            HairlineDivider()
                            SettingsSwitchRow("拦截境外来电", settings.blockOverseasCalls) {
                                vm.updateSettings { s -> s.copy(blockOverseasCalls = it) }
                            }
                            HairlineDivider()
                            Column(modifier = Modifier.padding(14.dp)) {
                                GlassPillButton(
                                    text = "+ 添加黑名单规则",
                                    onClick = { showAdd = true },
                                    containerColor = MaterialTheme.colorScheme.primary,
                                    contentColor = Color.White,
                                    modifier = Modifier.fillMaxWidth(),
                                )
                            }
                        }
                        if (blacklist.isNotEmpty()) {
                            GroupedCard {
                                blacklist.forEachIndexed { idx, entry ->
                                    if (idx > 0) HairlineDivider()
                                    Row(
                                        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                    ) {
                                        Column {
                                            Text(entry.pattern, fontWeight = FontWeight.SemiBold)
                                            Text(entry.label.ifBlank { "黑名单" }, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                        }
                                        IconButton(onClick = { vm.deleteBlacklist(entry.id) }) {
                                            Icon(Icons.Rounded.Delete, contentDescription = "移除")
                                        }
                                    }
                                }
                            }
                        }
                        if (showAdd) {
                            var pat by remember { mutableStateOf("") }
                            var lbl by remember { mutableStateOf("") }
                            AlertDialog(
                                onDismissRequest = { showAdd = false },
                                title = { Text("添加黑名单") },
                                text = {
                                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                        OutlinedTextField(value = pat, onValueChange = { pat = it }, label = { Text("号码或前缀（支持 *）") }, singleLine = true)
                                        OutlinedTextField(value = lbl, onValueChange = { lbl = it }, label = { Text("备注") }, singleLine = true)
                                    }
                                },
                                confirmButton = {
                                    TextButton(onClick = {
                                        vm.addBlacklist(pat, lbl, blockCalls = true, blockSms = true)
                                        showAdd = false
                                    }) { Text("添加") }
                                },
                                dismissButton = { TextButton(onClick = { showAdd = false }) { Text("取消") } },
                            )
                        }
                    }
                    SettingsPage.APPEARANCE -> {
                        GroupedCard {
                            listOf("system" to "跟随系统", "light" to "浅色模式", "dark" to "深色模式").forEachIndexed { idx, (k, label) ->
                                if (idx > 0) HairlineDivider()
                                Row(
                                    modifier = Modifier.fillMaxWidth().clickable { vm.updateSettings { s -> s.copy(themeMode = k) } }.padding(horizontal = 10.dp, vertical = 8.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    RadioButton(selected = settings.themeMode == k, onClick = { vm.updateSettings { s -> s.copy(themeMode = k) } })
                                    Text(label)
                                }
                            }
                            HairlineDivider()
                            Column(modifier = Modifier.padding(14.dp)) {
                                GlassPillButton(
                                    text = "导出设置与短信备份 (JSON)",
                                    onClick = {
                                        clipboard.setText(AnnotatedString(vm.exportBackupJson()))
                                        vm.showToast("已复制 JSON 备份到剪贴板")
                                    },
                                    containerColor = MaterialTheme.colorScheme.primary,
                                    contentColor = Color.White,
                                    modifier = Modifier.fillMaxWidth(),
                                )
                            }
                        }
                    }
                    SettingsPage.TERMINAL -> {
                        var cmd by rememberSaveable { mutableStateOf("AT+CSQ") }
                        GroupedCard {
                            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    OutlinedTextField(
                                        value = cmd,
                                        onValueChange = { cmd = it },
                                        placeholder = { Text("AT+CSQ") },
                                        singleLine = true,
                                        shape = RoundedCornerShape(12.dp),
                                        modifier = Modifier.weight(1f),
                                    )
                                    GlassPillButton(
                                        text = "发送",
                                        onClick = { vm.sendRawAt(cmd) },
                                        containerColor = MaterialTheme.colorScheme.primary,
                                        contentColor = Color.White,
                                    )
                                }
                                if (lastAtReply.isNotBlank()) {
                                    Surface(shape = RoundedCornerShape(12.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
                                        Text(lastAtReply, fontFamily = FontFamily.Monospace, fontSize = 12.sp, modifier = Modifier.padding(10.dp))
                                    }
                                }
                                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                                    Text("运行日志", fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                                    TextButton(onClick = { vm.clearLogs() }) { Text("清空") }
                                }
                                LazyColumn(modifier = Modifier.heightIn(max = 260.dp)) {
                                    items(logs.reversed()) { entry ->
                                        Text(
                                            "[${entry.level}] ${entry.message}",
                                            fontFamily = FontFamily.Monospace,
                                            fontSize = 11.5.sp,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            modifier = Modifier.padding(vertical = 2.dp),
                                        )
                                    }
                                }
                            }
                        }
                    }
                    SettingsPage.ABOUT, SettingsPage.ROOT -> {
                        GroupedCard {
                            SettingsInfoRow("分支版本", "dji · 1.0.0-dji")
                            HairlineDivider()
                            SettingsInfoRow("支持硬件", "DJI 4G（2ca3:4006 / QDC507）")
                            HairlineDivider()
                            SettingsInfoRow("作者", "砂糖橘猫")
                            HairlineDivider()
                            SettingsInfoRow("博客", "www.qwq.cool")
                            HairlineDivider()
                            SettingsInfoRow("联系邮箱", "info@limecn.com")
                        }
                        Text(
                            "源码仅限部署者本人非商业使用，详见仓库 LICENSE。",
                            fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(horizontal = 6.dp),
                        )
                    }
                }
                Spacer(Modifier.height(16.dp))
            }
        }
    }

    if (page == SettingsPage.ROOT) rootPane() else subPane(page)
}

@Composable
private fun SettingsSwitchRow(title: String, checked: Boolean, onCheckedChange: (Boolean) -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(title, modifier = Modifier.weight(1f).padding(end = 8.dp), fontSize = 14.5.sp)
        ApplePillSwitch(checked = checked, onCheckedChange = onCheckedChange)
    }
}

@Composable
private fun SettingsInfoRow(label: String, value: String) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, fontSize = 14.sp)
        Text(value, fontSize = 13.5.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
