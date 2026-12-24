package cool.qwq.djicellular

import android.app.Activity
import android.content.Intent
import android.net.VpnService
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.lifecycle.viewmodel.compose.viewModel
import cool.qwq.djicellular.ui.AdaptiveApp
import cool.qwq.djicellular.ui.theme.DjiTheme
import cool.qwq.djicellular.vpn.DjiVpnService

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)

        setContent {
            val vm: DjiAppViewModel = viewModel()
            val settings by vm.settings.collectAsState()
            val darkTheme = when (settings.themeMode) {
                "dark" -> true
                "light" -> false
                else -> isSystemInDarkTheme()
            }

            val vpnLauncher = rememberLauncherForActivityResult(
                contract = ActivityResultContracts.StartActivityForResult(),
            ) { res ->
                if (res.resultCode == Activity.RESULT_OK) {
                    vm.launchVpnServiceNow(this)
                } else {
                    vm.showToast("未授予 VPN 权限，无法启动数据隧道")
                }
            }

            LaunchedEffect(Unit) {
                vm.onUsbIntentCheck()
            }

            DjiTheme(darkTheme = darkTheme) {
                AdaptiveApp(
                    vm = vm,
                    onRequestStartVpn = {
                        val prep: Intent? = VpnService.prepare(this)
                        if (prep != null) {
                            vpnLauncher.launch(prep)
                        } else {
                            vm.launchVpnServiceNow(this)
                        }
                    },
                    onRequestStopVpn = {
                        val stop = Intent(this, DjiVpnService::class.java).apply {
                            action = DjiVpnService.ACTION_STOP
                        }
                        startService(stop)
                    },
                )
            }
        }
    }
}
