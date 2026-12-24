# DJI 4G 助手（独立分支 `dji` · Android / Windows / Linux）

砂糖橘猫 · https://www.qwq.cool · info@limecn.com

## 使用许可

**源码公开，仅限部署者本人非商业使用。** 详见 [LICENSE](LICENSE)。

## 分支定位

本分支（`dji`）为 **DJI 4G 模块（`2ca3:4006` / 切换后的 `QDC507` 固件）专用独立应用**，与 `main` 分支完全解耦，现提供三端源码与发布包：

- **Android（`app/`）**：Jetpack Compose + Material 3，手机 / 平板分辨率自适应（`≥ 600dp` 左侧 `NavigationRail` 与双栏主从布局），支持 Android 8.0 / API 26+。
- **Windows / Linux 图形桌面端（`desktop/`）**：与主项目一致的苹果风格液态玻璃 UI（灵动药丸岛、弹簧胶囊滑块、浅色/深色/跟随系统、宽屏侧边栏 / 窄屏浮动 Dock），通过 `pywebview`（Windows WebView2）或独立无地址栏应用窗口启动，支持 `pyserial` 与 `pyusb` 直连。
- **仅支持 DJI 4G 模块**：在 USB 探测与 `ATI` 身份校验阶段自动拒绝普通 `EC20`/`EC25`/`EC21` 模组。
- **精简聚焦**：已移除旁路由、AdGuard Home、Docker、热点、eSIM、多卡多待等功能。
- **为后续 iOS 复用预留边界**：Android 端 `core/`、`sms/PduCodec.kt`、`vpn/RndisProtocol.kt` 均不依赖 `android.*`，后续可平滑迁移至 KMP / Swift。

## 下载三端安装包（Releases）

推送标签 `dji-v*` 后，GitHub Actions（`.github/workflows/dji-release.yml`）会自动构建并发布三端包至仓库 Releases 页面：

| 平台 | 文件名 | 说明 |
| --- | --- | --- |
| Android（手机 / 平板） | `dji-4g-android-dji-v1.0.0.apk` | Debug 签名测试构建，Android 8.0+ |
| Windows（x64 图形桌面） | `dji-4g-desktop-windows-x64-dji-v1.0.0.zip` | 解压后运行 `dji-4g-assistant.exe` |
| Linux（x64 图形桌面） | `dji-4g-desktop-linux-x64-dji-v1.0.0.tar.gz` | 解压后运行 `sudo bash install_linux.sh` 安装快捷方式与 udev 规则 |

## 免刷固件使用说明与硬件能力真相

无需刷写任何第三方固件，所有工作模式切换均通过标准 `AT+QCFG="usbnet",N` 指令写入 NVRAM：

| 功能 | 实况说明 |
| --- | --- |
| USB 直连识别 / AT 控制 / 信号监测 | Android 通过 `UsbManager` 接管 Bulk 接口（免 root）；桌面端优先串口（COM / `ttyACM` / `ttyUSB`），失败自动回退 `pyusb` Bulk AT。 |
| 短信收发（含中文 UCS-2 & 30s 验证码雷达） | 完整支持 PDU 编解码；验证码雷达 30 秒后仅移出置顶，不删除原短信。 |
| 上网模式切换 | 通过 `AT+QCFG="usbnet",1` 切至 RNDIS 模式。Android 端由 `DjiVpnService` 探测 USB 网卡并建立本地 VPN 隧道（若 ROM 屏蔽 USB 以太网接收，会如实停留在 `WAITING_DHCP`）；桌面端由系统原生识别 RNDIS/ECM/NCM/MBIM 网卡。 |
| 拨号 / 接打电话 | 实现真实 `ATD` / `ATA` / `ATH` / `AT+CLCC` / `AT+CMUT` / `AT+CHLD=2` / `AT+VTS` 信令控制，并动态检测 USB Audio Class (`0x01`)。绝大多数一代 DJI 4G 模块不开放 USB 双向音频流，界面会如实提示无音频通道，不伪造通话音频。 |

## 本地源码运行与构建

### Windows / Linux 图形桌面端

```bash
pip install -r desktop/requirements.txt
python desktop/run_desktop.py
```

Linux 用户建议先配置 udev 规则免 root 访问设备：

```bash
sudo cp desktop/99-dji-cellular.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

### Android 端

使用 **Android Studio**（推荐 Ladybug+，自带 JDK 17 与 Android SDK 35）打开仓库根目录同步构建，或在配置好 JDK 17、`ANDROID_HOME`、Gradle 8.10.2 后执行：

```bash
gradle testDebugUnitTest assembleDebug
```

## 后续 iOS 适配说明

`core/`、`sms/PduCodec.kt` 与 `vpn/RndisProtocol.kt` 已保持纯 Kotlin 零平台依赖。后续若适配 iOS，仅需为 `ModemAtTransport`、`DataTunnelController`、`VoiceAudioBridge` 分别提供 iOS 平台实现，并按苹果 USB / `NetworkExtension` 权限要求打包。
