package cool.qwq.djicellular.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cool.qwq.djicellular.DjiAppViewModel
import cool.qwq.djicellular.core.DjiAtParser
import cool.qwq.djicellular.core.SmsRecord

@Composable
fun SmsScreen(vm: DjiAppViewModel, isTablet: Boolean) {
    val smsList by vm.smsList.collectAsState()
    val settings by vm.settings.collectAsState()
    val clipboard = LocalClipboardManager.current

    var query by rememberSaveable { mutableStateOf("") }
    var selectedPhone by rememberSaveable { mutableStateOf<String?>(null) }
    var showCompose by remember { mutableStateOf(false) }

    val otpItems = remember(smsList, settings.otpRadarEnabled) {
        if (!settings.otpRadarEnabled) emptyList()
        else smsList.filter { it.otpCode != null && !it.radarDismissed }.take(4)
    }

    val threads = remember(smsList, query) {
        val filtered = if (query.isBlank()) smsList else smsList.filter {
            it.phone.contains(query, true) || it.body.contains(query, true)
        }
        filtered.groupBy { it.phone }.values.map { msgs ->
            msgs.maxByOrNull { it.createdAtMs }!! to msgs.count { it.incoming && !it.read }
        }.sortedByDescending { it.first.createdAtMs }
    }

    val listPane: @Composable (Modifier) -> Unit = { mod ->
        Column(modifier = mod.padding(horizontal = 16.dp, vertical = 8.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("信息", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                TextButton(onClick = { showCompose = true }) {
                    Icon(Icons.Rounded.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                    Text("新建")
                }
            }

            // 30-second auto-dismiss OTP Radar (never deletes underlying SMS)
            if (otpItems.isNotEmpty()) {
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = MaterialTheme.colorScheme.surface,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 6.dp),
                ) {
                    Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("验证码雷达（30 秒后仅移出置顶）", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.primary)
                        otpItems.forEach { otp ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(12.dp))
                                    .background(MaterialTheme.colorScheme.surfaceVariant)
                                    .padding(horizontal = 12.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Column {
                                    Text(otp.otpSource ?: "验证码", fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    Text(otp.otpCode.orEmpty(), fontSize = 20.sp, fontWeight = FontWeight.Bold)
                                }
                                Row {
                                    IconButton(onClick = {
                                        clipboard.setText(AnnotatedString(otp.otpCode.orEmpty()))
                                        vm.showToast("已复制验证码")
                                    }) {
                                        Icon(Icons.Rounded.ContentCopy, contentDescription = "复制")
                                    }
                                    IconButton(onClick = { vm.dismissOtp(otp.id) }) {
                                        Icon(Icons.Rounded.Close, contentDescription = "移出雷达")
                                    }
                                }
                            }
                        }
                    }
                }
            }

            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                placeholder = { Text("搜索号码或内容") },
                singleLine = true,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 6.dp),
            )

            if (threads.isEmpty()) {
                Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    Text("暂无短信", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            } else {
                LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(threads, key = { it.first.phone }) { (latest, unread) ->
                        val displayPhone = if (settings.privacyMask) DjiAtParser.maskPhone(latest.phone) else latest.phone
                        Surface(
                            shape = RoundedCornerShape(16.dp),
                            color = if (selectedPhone == latest.phone && isTablet) MaterialTheme.colorScheme.primary.copy(alpha = 0.12f) else MaterialTheme.colorScheme.surface,
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    selectedPhone = latest.phone
                                    vm.markThreadRead(latest.phone)
                                },
                        ) {
                            Row(
                                modifier = Modifier.padding(14.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(displayPhone, fontWeight = FontWeight.SemiBold)
                                    Text(
                                        latest.body,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                        fontSize = 13.sp,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                if (unread > 0) {
                                    Box(
                                        modifier = Modifier
                                            .clip(RoundedCornerShape(99.dp))
                                            .background(MaterialTheme.colorScheme.primary)
                                            .padding(horizontal = 8.dp, vertical = 2.dp),
                                    ) {
                                        Text(unread.toString(), color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (isTablet) {
        Row(modifier = Modifier.fillMaxSize()) {
            listPane(Modifier.weight(0.9f).fillMaxHeight())
            Surface(
                modifier = Modifier
                    .weight(1.1f)
                    .fillMaxHeight()
                    .padding(top = 12.dp, end = 16.dp, bottom = 12.dp),
                shape = RoundedCornerShape(24.dp),
                color = MaterialTheme.colorScheme.surface,
            ) {
                val p = selectedPhone
                if (p == null) {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        Text("选择会话查看详情", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                } else {
                    ThreadPane(
                        phone = p,
                        messages = smsList.filter { it.phone == p }.sortedBy { it.createdAtMs },
                        showBack = false,
                        onBack = { selectedPhone = null },
                        onSend = { text, done -> vm.sendSms(p, text, done) },
                        maskPhone = settings.privacyMask,
                    )
                }
            }
        }
    } else {
        val p = selectedPhone
        if (p != null) {
            ThreadPane(
                phone = p,
                messages = smsList.filter { it.phone == p }.sortedBy { it.createdAtMs },
                showBack = true,
                onBack = { selectedPhone = null },
                onSend = { text, done -> vm.sendSms(p, text, done) },
                maskPhone = settings.privacyMask,
            )
        } else {
            Box(modifier = Modifier.fillMaxSize()) {
                listPane(Modifier.fillMaxSize())
                FloatingActionButton(
                    onClick = { showCompose = true },
                    modifier = Modifier
                        .align(Alignment.BottomEnd)
                        .padding(16.dp),
                    containerColor = MaterialTheme.colorScheme.primary,
                    contentColor = Color.White,
                ) {
                    Icon(Icons.Rounded.Add, contentDescription = "写短信")
                }
            }
        }
    }

    if (showCompose) {
        var phone by rememberSaveable { mutableStateOf("") }
        var body by rememberSaveable { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showCompose = false },
            title = { Text("发送短信") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(value = phone, onValueChange = { phone = it }, label = { Text("收件号码") }, singleLine = true)
                    OutlinedTextField(value = body, onValueChange = { body = it }, label = { Text("短信内容（支持中文 UCS-2）") }, minLines = 3)
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    vm.sendSms(phone, body) { ok ->
                        if (ok) {
                            selectedPhone = phone.trim()
                            showCompose = false
                        }
                    }
                }) { Text("发送") }
            },
            dismissButton = {
                TextButton(onClick = { showCompose = false }) { Text("取消") }
            },
        )
    }
}

@Composable
private fun ThreadPane(
    phone: String,
    messages: List<SmsRecord>,
    showBack: Boolean,
    onBack: () -> Unit,
    onSend: (String, (Boolean) -> Unit) -> Unit,
    maskPhone: Boolean,
) {
    var draft by rememberSaveable(phone) { mutableStateOf("") }
    Column(modifier = Modifier.fillMaxSize().padding(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (showBack) {
                IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = "返回") }
            }
            Text(
                if (maskPhone) DjiAtParser.maskPhone(phone) else phone,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
            )
        }
        Spacer(Modifier.height(8.dp))
        LazyColumn(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            items(messages, key = { it.id }) { m ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = if (m.incoming) Arrangement.Start else Arrangement.End,
                ) {
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = if (m.incoming) MaterialTheme.colorScheme.surfaceVariant else MaterialTheme.colorScheme.primary,
                    ) {
                        Text(
                            text = m.body,
                            color = if (m.incoming) MaterialTheme.colorScheme.onSurface else Color.White,
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                        )
                    }
                }
            }
        }
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(top = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            OutlinedTextField(
                value = draft,
                onValueChange = { draft = it },
                placeholder = { Text("输入短信内容") },
                modifier = Modifier.weight(1f),
                shape = RoundedCornerShape(22.dp),
                singleLine = true,
            )
            IconButton(
                onClick = {
                    val sending = draft
                    onSend(sending) { ok -> if (ok) draft = "" }
                },
            ) {
                Icon(Icons.AutoMirrored.Rounded.Send, contentDescription = "发送", tint = MaterialTheme.colorScheme.primary)
            }
        }
    }
}
