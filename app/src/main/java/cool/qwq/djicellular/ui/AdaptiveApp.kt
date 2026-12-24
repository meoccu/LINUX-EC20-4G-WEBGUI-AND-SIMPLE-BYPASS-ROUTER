package cool.qwq.djicellular.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.CellTower
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.KeyboardArrowUp
import androidx.compose.material.icons.rounded.Message
import androidx.compose.material.icons.rounded.Schedule
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.SignalCellularAlt
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cool.qwq.djicellular.DjiAppViewModel
import cool.qwq.djicellular.core.CallPhase
import cool.qwq.djicellular.core.ConnectionState
import cool.qwq.djicellular.core.ModemTelemetry
import cool.qwq.djicellular.ui.components.ApplePillSwitch
import cool.qwq.djicellular.ui.components.GlassPillButton
import cool.qwq.djicellular.ui.screens.ActiveCallOverlay
import cool.qwq.djicellular.ui.screens.DialerScreen
import cool.qwq.djicellular.ui.screens.HistoryScreen
import cool.qwq.djicellular.ui.screens.NetworkScreen
import cool.qwq.djicellular.ui.screens.SettingsScreen
import cool.qwq.djicellular.ui.screens.SmsScreen

private enum class DjiTab(val label: String, val icon: ImageVector) {
    DIALER("拨号", Icons.Rounded.Call),
    SMS("信息", Icons.Rounded.Message),
    HISTORY("最近通话", Icons.Rounded.Schedule),
    NETWORK("网络", Icons.Rounded.CellTower),
    SETTINGS("设置", Icons.Rounded.Settings),
}

@Composable
fun AdaptiveApp(
    vm: DjiAppViewModel,
    onRequestStartVpn: () -> Unit,
    onRequestStopVpn: () -> Unit,
) {
    var activeTab by rememberSaveable { mutableStateOf(DjiTab.DIALER) }
    var islandExpanded by remember { mutableStateOf(false) }
    val snackbarHostState = remember { SnackbarHostState() }

    val connState by vm.connectionState.collectAsState()
    val statusText by vm.statusText.collectAsState()
    val telemetry by vm.telemetry.collectAsState()
    val smsList by vm.smsList.collectAsState()
    val activeCall by vm.activeCall.collectAsState()
    val toast by vm.toast.collectAsState()

    val unreadCount = remember(smsList) { smsList.count { it.incoming && !it.read } }
    val isDark = MaterialTheme.colorScheme.background.luminance() < 0.3f

    LaunchedEffect(toast) {
        toast?.let {
            snackbarHostState.showSnackbar(it)
            vm.clearToast()
        }
    }

    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        // Matches main project desktop/tablet sidebar layout at >= 600dp and floating pill dock on phones
        val isTablet = maxWidth >= 600.dp

        Box(modifier = Modifier.fillMaxSize()) {
            Scaffold(
                containerColor = MaterialTheme.colorScheme.background,
                snackbarHost = { SnackbarHost(snackbarHostState) },
            ) { innerPadding ->
                Row(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(bottom = if (isTablet) 0.dp else innerPadding.calculateBottomPadding()),
                ) {
                    if (isTablet) {
                        // Left sidebar matching the main project desktop/tablet layout
                        Surface(
                            modifier = Modifier
                                .width(212.dp)
                                .fillMaxHeight(),
                            color = if (isDark) Color(0xFF141416) else Color(0xFFF7F7FA),
                            tonalElevation = 0.dp,
                        ) {
                            Column(
                                modifier = Modifier
                                    .fillMaxSize()
                                    .statusBarsPadding()
                                    .padding(horizontal = 12.dp, vertical = 18.dp),
                                verticalArrangement = Arrangement.spacedBy(4.dp),
                            ) {
                                Text(
                                    text = "DJI 4G 助手",
                                    fontSize = 20.sp,
                                    fontWeight = FontWeight.Bold,
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                                )
                                Spacer(Modifier.height(6.dp))
                                DjiTab.entries.forEach { tab ->
                                    val selected = activeTab == tab
                                    val bg = if (selected) {
                                        if (isDark) Color(0x2E0A84FF) else Color(0x18007AFF)
                                    } else {
                                        Color.Transparent
                                    }
                                    val fg = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .clip(RoundedCornerShape(12.dp))
                                            .background(bg)
                                            .clickable { activeTab = tab }
                                            .padding(horizontal = 12.dp, vertical = 11.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                                    ) {
                                        TabIcon(tab, if (tab == DjiTab.SMS) unreadCount else 0, tint = fg)
                                        Text(
                                            text = tab.label,
                                            fontSize = 14.5.sp,
                                            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
                                            color = fg,
                                        )
                                    }
                                }
                            }
                        }
                        VerticalDivider(
                            thickness = 0.6.dp,
                            color = if (isDark) Color(0x1FFFFFFF) else Color(0x14000000),
                        )
                    }

                    Box(modifier = Modifier.fillMaxSize().weight(1f)) {
                        Column(modifier = Modifier.fillMaxSize()) {
                            // Top Dynamic Island pill matching the main project header
                            DynamicIslandBar(
                                connectionState = connState,
                                statusText = statusText,
                                telemetry = telemetry,
                                expanded = islandExpanded,
                                onToggle = { islandExpanded = !islandExpanded },
                                onToggleRadio = { vm.setRadioEnabled(it) },
                                onRefresh = {
                                    islandExpanded = false
                                    vm.rescanUsb()
                                },
                            )

                            Box(
                                modifier = Modifier
                                    .fillMaxSize()
                                    .weight(1f)
                                    .padding(bottom = if (isTablet) 0.dp else 78.dp),
                            ) {
                                when (activeTab) {
                                    DjiTab.DIALER -> DialerScreen(vm = vm, isTablet = isTablet)
                                    DjiTab.SMS -> SmsScreen(vm = vm, isTablet = isTablet)
                                    DjiTab.HISTORY -> HistoryScreen(vm = vm, isTablet = isTablet)
                                    DjiTab.NETWORK -> NetworkScreen(
                                        vm = vm,
                                        isTablet = isTablet,
                                        onRequestStartVpn = onRequestStartVpn,
                                        onRequestStopVpn = onRequestStopVpn,
                                    )
                                    DjiTab.SETTINGS -> SettingsScreen(vm = vm, isTablet = isTablet)
                                }
                            }
                        }

                        // Phone floating Liquid Glass pill dock matching main project
                        if (!isTablet) {
                            Box(
                                modifier = Modifier
                                    .align(Alignment.BottomCenter)
                                    .navigationBarsPadding()
                                    .padding(horizontal = 14.dp, vertical = 10.dp),
                            ) {
                                Surface(
                                    shape = RoundedCornerShape(999.dp),
                                    color = if (isDark) Color(0xE61C1C1E) else Color(0xEBFFFFFF),
                                    border = BorderStroke(0.8.dp, if (isDark) Color(0x2AFFFFFF) else Color(0x16000000)),
                                    shadowElevation = 10.dp,
                                    tonalElevation = 0.dp,
                                ) {
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .padding(horizontal = 6.dp, vertical = 6.dp),
                                        horizontalArrangement = Arrangement.SpaceEvenly,
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        DjiTab.entries.forEach { tab ->
                                            val selected = activeTab == tab
                                            val fg = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
                                            Column(
                                                modifier = Modifier
                                                    .weight(1f)
                                                    .clip(CircleShape)
                                                    .background(if (selected) Color(0x16007AFF) else Color.Transparent)
                                                    .clickable { activeTab = tab }
                                                    .padding(vertical = 6.dp),
                                                horizontalAlignment = Alignment.CenterHorizontally,
                                            ) {
                                                TabIcon(tab, if (tab == DjiTab.SMS) unreadCount else 0, tint = fg)
                                                Text(
                                                    text = if (tab == DjiTab.HISTORY) "通话" else tab.label,
                                                    fontSize = 10.sp,
                                                    fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                                                    color = fg,
                                                )
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            AnimatedVisibility(visible = activeCall.phase != CallPhase.IDLE) {
                ActiveCallOverlay(vm = vm, call = activeCall)
            }
        }
    }
}

@Composable
private fun TabIcon(tab: DjiTab, badgeCount: Int, tint: Color) {
    if (badgeCount > 0) {
        BadgedBox(badge = { Badge { Text(badgeCount.toString()) } }) {
            Icon(tab.icon, contentDescription = tab.label, tint = tint, modifier = Modifier.size(21.dp))
        }
    } else {
        Icon(tab.icon, contentDescription = tab.label, tint = tint, modifier = Modifier.size(21.dp))
    }
}

@Composable
private fun DynamicIslandBar(
    connectionState: ConnectionState,
    statusText: String,
    telemetry: ModemTelemetry,
    expanded: Boolean,
    onToggle: () -> Unit,
    onToggleRadio: (Boolean) -> Unit,
    onRefresh: () -> Unit,
) {
    val isDark = MaterialTheme.colorScheme.background.luminance() < 0.3f
    val connected = connectionState == ConnectionState.CONNECTED
    val dotColor = when (connectionState) {
        ConnectionState.CONNECTED -> Color(0xFF34C759)
        ConnectionState.PROBING, ConnectionState.AWAITING_PERMISSION -> Color(0xFFFF9500)
        ConnectionState.REJECTED_NON_DJI, ConnectionState.ERROR -> Color(0xFFFF3B30)
        ConnectionState.DISCONNECTED -> Color(0xFF8E8E93)
    }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .statusBarsPadding()
            .padding(horizontal = 16.dp, vertical = 10.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Surface(
            modifier = Modifier
                .widthIn(max = 600.dp)
                .fillMaxWidth()
                .clip(RoundedCornerShape(if (expanded) 22.dp else 999.dp))
                .clickable(onClick = onToggle),
            shape = RoundedCornerShape(if (expanded) 22.dp else 999.dp),
            color = if (isDark) Color(0xFF1C1C1E) else Color(0xEBFFFFFF),
            border = BorderStroke(0.7.dp, if (isDark) Color(0x26FFFFFF) else Color(0x14000000)),
            shadowElevation = if (isDark) 0.dp else 2.dp,
            tonalElevation = 0.dp,
        ) {
            Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Box(
                            modifier = Modifier
                                .size(7.dp)
                                .clip(CircleShape)
                                .background(dotColor),
                        )
                        Text(
                            text = if (connected) {
                                if (telemetry.radioEnabled) telemetry.carrier.ifBlank { "DJI 4G" } else "飞行模式"
                            } else {
                                statusText
                            },
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        if (connected) {
                            Text(
                                text = telemetry.usbNetMode?.let { "模式 ${it.code}" } ?: "DJI 4G",
                                fontSize = 11.5.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Icon(
                                Icons.Rounded.SignalCellularAlt,
                                contentDescription = null,
                                modifier = Modifier.size(16.dp),
                                tint = if (telemetry.radioEnabled && (telemetry.bars ?: 0) > 0) Color(0xFF1C1C1E) else Color(0xFF8E8E93),
                            )
                        }
                        Icon(
                            if (expanded) Icons.Rounded.KeyboardArrowUp else Icons.Rounded.KeyboardArrowDown,
                            contentDescription = null,
                            modifier = Modifier.size(16.dp),
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }

                AnimatedVisibility(visible = expanded) {
                    Column(
                        modifier = Modifier.padding(top = 12.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            IslandStat("RSRP", telemetry.rsrp?.let { "$it dBm" } ?: "—")
                            IslandStat("CSQ", telemetry.csq?.toString() ?: "—")
                            IslandStat("SINR", telemetry.sinr?.let { "$it dB" } ?: "—")
                            IslandStat("频段", telemetry.band.ifBlank { "—" })
                        }
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text("4G 射频总开关", fontSize = 13.sp, fontWeight = FontWeight.Medium)
                            ApplePillSwitch(
                                checked = telemetry.radioEnabled,
                                onCheckedChange = onToggleRadio,
                                enabled = connected,
                            )
                        }
                        GlassPillButton(
                            text = "刷新硬件状态",
                            onClick = onRefresh,
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun IslandStat(label: String, value: String) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text(value, fontSize = 13.5.sp, fontWeight = FontWeight.Bold)
        Text(label, fontSize = 10.5.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
