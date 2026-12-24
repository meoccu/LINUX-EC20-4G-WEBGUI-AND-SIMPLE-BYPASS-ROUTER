package cool.qwq.djicellular.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cool.qwq.djicellular.DjiAppViewModel
import cool.qwq.djicellular.core.DjiAtParser
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun HistoryScreen(vm: DjiAppViewModel, isTablet: Boolean) {
    val calls by vm.calls.collectAsState()
    val settings by vm.settings.collectAsState()
    var filter by remember { mutableStateOf("all") }
    val fmt = remember { SimpleDateFormat("MM-dd HH:mm", Locale.getDefault()) }

    val filtered = remember(calls, filter) {
        if (filter == "all") calls else calls.filter { it.direction == filter }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = if (isTablet) 24.dp else 16.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("最近通话", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("all" to "全部", "in" to "呼入", "out" to "呼出", "missed" to "未接").forEach { (key, lbl) ->
                FilterChip(
                    selected = filter == key,
                    onClick = { filter = key },
                    label = { Text(lbl) },
                )
            }
        }
        if (filtered.isEmpty()) {
            Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text("暂无通话记录", color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(filtered, key = { it.id }) { rec ->
                    val displayPhone = if (settings.privacyMask) DjiAtParser.maskPhone(rec.phone) else rec.phone
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = MaterialTheme.colorScheme.surface,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { vm.dial(rec.phone) },
                    ) {
                        Row(
                            modifier = Modifier.padding(14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    displayPhone,
                                    fontWeight = FontWeight.SemiBold,
                                    color = if (rec.direction == "missed") Color(0xFFFF3B30) else MaterialTheme.colorScheme.onSurface,
                                )
                                Text(
                                    listOfNotNull(
                                        when (rec.direction) {
                                            "in" -> "呼入"
                                            "out" -> "呼出"
                                            else -> "未接"
                                        },
                                        "${rec.durationSec}s",
                                        fmt.format(Date(rec.createdAtMs)),
                                        rec.note.ifBlank { null },
                                    ).joinToString(" · "),
                                    fontSize = 12.sp,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            Row {
                                IconButton(onClick = { vm.dial(rec.phone) }) {
                                    Icon(Icons.Rounded.Call, contentDescription = "回拨", tint = Color(0xFF34C759))
                                }
                                IconButton(onClick = { vm.deleteCalls(listOf(rec.id)) }) {
                                    Icon(Icons.Rounded.Delete, contentDescription = "删除", tint = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
