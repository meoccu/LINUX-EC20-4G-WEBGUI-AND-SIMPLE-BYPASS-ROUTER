package cool.qwq.djicellular.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.CallEnd
import androidx.compose.material.icons.rounded.Dialpad
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.MicOff
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cool.qwq.djicellular.DjiAppViewModel
import cool.qwq.djicellular.core.ActiveCallUi
import cool.qwq.djicellular.core.CallPhase
import kotlinx.coroutines.delay

@Composable
fun ActiveCallOverlay(vm: DjiAppViewModel, call: ActiveCallUi) {
    var elapsedSec by remember(call.answeredAtMs) { mutableLongStateOf(0L) }
    var showKeypad by remember { mutableStateOf(false) }

    LaunchedEffect(call.phase, call.answeredAtMs) {
        if (call.phase == CallPhase.ACTIVE && call.answeredAtMs > 0L) {
            while (true) {
                elapsedSec = ((System.currentTimeMillis() - call.answeredAtMs) / 1000L).coerceAtLeast(0L)
                delay(1000L)
            }
        }
    }

    val timerText = if (call.phase == CallPhase.ACTIVE) {
        "%02d:%02d".format(elapsedSec / 60, elapsedSec % 60)
    } else {
        call.statusHint.ifBlank { if (call.phase == CallPhase.RINGING) "来电中..." else "呼叫中..." }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(
                Brush.verticalGradient(listOf(Color(0xFF1C1C24), Color(0xFF0A0A0E))),
            )
            .padding(28.dp),
    ) {
        Column(
            modifier = Modifier.fillMaxSize(),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Spacer(Modifier.height(48.dp))
                Text(call.phone, fontSize = 32.sp, fontWeight = FontWeight.Bold, color = Color.White)
                Spacer(Modifier.height(8.dp))
                Text(timerText, fontSize = 15.sp, color = Color.White.copy(alpha = 0.78f))
                if (!call.audioAvailable && call.phase != CallPhase.IDLE) {
                    Spacer(Modifier.height(10.dp))
                    Surface(
                        shape = RoundedCornerShape(99.dp),
                        color = Color(0xFFFF9500).copy(alpha = 0.24f),
                    ) {
                        Text(
                            text = "无 USB 音频流（仅信令控制）",
                            color = Color(0xFFFFD60A),
                            fontSize = 12.sp,
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                        )
                    }
                }
            }

            if (call.phase == CallPhase.ACTIVE) {
                if (showKeypad) {
                    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        listOf("123", "456", "789", "*0#").forEach { row ->
                            Row(horizontalArrangement = Arrangement.spacedBy(18.dp)) {
                                row.forEach { ch ->
                                    Box(
                                        modifier = Modifier
                                            .size(64.dp)
                                            .clip(CircleShape)
                                            .background(Color.White.copy(alpha = 0.16f))
                                            .clickable { vm.sendDtmf(ch) },
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        Text(ch.toString(), color = Color.White, fontSize = 24.sp)
                                    }
                                }
                            }
                        }
                    }
                } else {
                    Row(horizontalArrangement = Arrangement.spacedBy(24.dp)) {
                        CallRoundBtn(
                            icon = if (call.muted) Icons.Rounded.MicOff else Icons.Rounded.Mic,
                            label = if (call.muted) "已静音" else "麦克风",
                            active = !call.muted,
                            onClick = { vm.toggleMute() },
                        )
                        CallRoundBtn(
                            icon = if (call.held) Icons.Rounded.PlayArrow else Icons.Rounded.Pause,
                            label = if (call.held) "已保持" else "保持",
                            active = call.held,
                            onClick = { vm.toggleHold() },
                        )
                        CallRoundBtn(
                            icon = Icons.Rounded.Dialpad,
                            label = "键盘",
                            active = showKeypad,
                            onClick = { showKeypad = !showKeypad },
                        )
                    }
                }
            }

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(bottom = 32.dp),
                horizontalArrangement = Arrangement.SpaceEvenly,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (call.phase == CallPhase.RINGING) {
                    Box(
                        modifier = Modifier
                            .size(72.dp)
                            .clip(CircleShape)
                            .background(Color(0xFF34C759))
                            .clickable { vm.answerCall() },
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(Icons.Rounded.Call, contentDescription = "接听", tint = Color.White, modifier = Modifier.size(32.dp))
                    }
                }
                if (showKeypad) {
                    CallRoundBtn(
                        icon = Icons.Rounded.Dialpad,
                        label = "收起键盘",
                        active = true,
                        onClick = { showKeypad = false },
                    )
                }
                Box(
                    modifier = Modifier
                        .size(72.dp)
                        .clip(CircleShape)
                        .background(Color(0xFFFF3B30))
                        .clickable { vm.hangupCall() },
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(Icons.Rounded.CallEnd, contentDescription = "挂断", tint = Color.White, modifier = Modifier.size(32.dp))
                }
            }
        }
    }
}

@Composable
private fun CallRoundBtn(icon: ImageVector, label: String, active: Boolean, onClick: () -> Unit) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            modifier = Modifier
                .size(64.dp)
                .clip(CircleShape)
                .background(if (active) Color.White else Color.White.copy(alpha = 0.16f))
                .clickable(onClick = onClick),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                icon,
                contentDescription = label,
                tint = if (active) Color.Black else Color.White,
                modifier = Modifier.size(28.dp),
            )
        }
        Spacer(Modifier.height(6.dp))
        Text(label, fontSize = 11.5.sp, color = Color.White.copy(alpha = 0.85f))
    }
}
