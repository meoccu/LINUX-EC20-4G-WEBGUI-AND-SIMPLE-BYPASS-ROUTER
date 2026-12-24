# DJI 4G 助手（Android 独立分支 `dji`）

砂糖橘猫 · https://www.qwq.cool · info@limecn.com

## 使用许可

**源码公开，仅限部署者本人非商业使用。** 详见 [LICENSE](LICENSE)。

## 分支定位

本分支（`dji`）为 **DJI 4G 模块（`2ca3:4006` / 切换后的 `QDC507` 固件）专用 Android 应用源码**，与 `main` 分支完全独立：

- **仅支持 DJI 4G 模块**：在 USB 探测与 `ATI` 身份校验阶段自动拒绝普通 `EC20`/`EC25`/`EC21` 模组。
- **精简聚焦**：已移除旁路由、AdGuard Home、Docker、热点、eSIM、多卡多待等功能。
- **手机 / 平板分辨率自适应**：使用 Jetpack Compose + Material 3，`≥ 600dp` 自动切换左侧 `NavigationRail` 与双栏主从布局（拨号/信息/网络/设置），支持深色/浅色/跟随系统。
- **为后续 iOS 复用预留边界**：`core/`（AT 解析、身份分类、数据模型与传输接口）、`sms/PduCodec.kt`、`vpn/RndisProtocol.kt` 均不依赖 `android.*`，后续可平滑迁移至 KMP / Swift。

## 免刷固件使用说明与硬件能力真相

无需刷写任何第三方固件，所有工作模式切换均通过标准 `AT+QCFG="usbnet",N` 指令写入 NVRAM：

| 功能 | 实况说明 |
| --- | --- |
| USB 直连识别 / AT 控制 / 信号监测 | 通过 Android `UsbManager` 直接接管 Bulk 接口（优先 Interface 3 / Interface 0），免 root。 |
| 短信收发（含中文 UCS-2 & 30s 验证码雷达） | 完整支持 PDU 编解码；验证码雷达 30 秒后仅移出置顶，不删除原短信。 |
| 手机上网（免 root） | 通过 `AT+QCFG="usbnet",1` 切至 RNDIS 模式后，由应用内 `DjiVpnService` 探测 USB 网卡并建立本地 VPN 隧道。若特定手机 ROM 屏蔽 USB 以太网接收，界面会如实停留在 `WAITING_DHCP`，不会伪造联网成功。 |
| 拨号 / 接打电话 | 应用实现真实 `ATD` / `ATA` / `ATH` / `AT+CLCC` / `AT+CMUT` / `AT+CHLD=2` / `AT+VTS` 信令控制；同时动态检测 USB Audio Class (`0x01`) 与 `AT+QPCMV?`。绝大多数一代 DJI 4G 模块硬件/定制固件不开放 USB 双向音频流，届时会如实提示「无 USB 音频通道（仅信令控制）」，不伪造通话音频。 |

## 构建方式

使用 **Android Studio**（推荐 Ladybug+，自带 JDK 17 与 Android SDK 35）打开本目录，等待 Gradle 同步后直接运行到支持 USB OTG 的 Android 手机或平板（Android 8.0 / API 26+）。

或配置好 JDK 17 与 `ANDROID_HOME` 后执行：

```bash
gradle assembleDebug
```

## 后续 iOS 适配说明

`core/`、`sms/PduCodec.kt` 与 `vpn/RndisProtocol.kt` 已保持纯 Kotlin 零平台依赖。后续若适配 iOS，仅需为 `ModemAtTransport`、`DataTunnelController`、`VoiceAudioBridge` 分别提供 iOS 平台实现，并按苹果 USB / `NetworkExtension` 权限要求打包。
