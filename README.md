# EC20 网关 3.2.0

砂糖橘猫 · https://www.qwq.cool · info@limecn.com

## 使用许可

**源码公开，仅限部署者本人非商业使用。** 允许个人修改后自用。禁止商用、组织内部使用、代部署、共享服务及对外提供接口。详见 [个人非商业使用许可协议](LICENSE)。第三方组件按各自许可使用。

## 功能与部署条件

用于在 Linux 主机上统一管理 **移远 EC20** 与 **DJI 4G 模组（如 `2ca3:4006` / `QDC507`）** 的电话、短信、SIM 卡、USB 工作模式与网络设置。支持两类模组同时接入同一台 Linux 主机，自动识别芯片与固件差异并按各自能力下发调控：

- **自动区分与独立调控**　EC20（`2c7c:*`）支持 VoLTE 语音、USB UAC 音频、短信、数据、eSIM 与 QMI/ECM/MBIM/RNDIS 模式切换；DJI 4G 模组（`2ca3:4006` 或切换后的 `QDC507`/`EG25-G` 固件）支持短信、数据、信号监测与 `usbnet`（0=短信/AT 私有模式，1=USB 网卡，2=ECM，3=NCM，4=MBIM）模式切换。语音与音频控制严格限定在支持通话的模组上，后端拒绝无效请求。
- **硬件接入**　附带 Linux 宿主机桥接守护脚本 `scripts/modem_bridge.py`、DJI USB 模式工具 `scripts/dji_usb_mode.py` 及 udev 规则 `scripts/99-cellular-modems.rules`。未连接硬件桥接时不会生成虚构信号、音频或通话记录。
- **可选 DNS 服务**　仓库不分发 AdGuard Home 二进制文件。需要该功能时，请在构建前按照 [安装说明](bin/adguardhome/README.md) 放置官方压缩包。
- **验证范围**　已完成应用层自动化回归测试（含 EC20 + DJI 共存、鉴权、并发与异常保护），实际硬件联调需在目标 Linux 主机执行。

## 首次部署

使用 Linux amd64 或 arm64、Docker Compose v2 和 Python 3。在解压后的项目目录执行以下命令。构建时需要联网下载基础镜像和软件依赖。

    python3 scripts/init_env.py
    docker compose config --quiet
    docker compose up -d --build
    docker compose ps

在本机打开 http://127.0.0.1:8000 ，使用 .env 中的 ADMIN_PASSWORD 登录。脚本不会覆盖现有 .env。请限制文件权限，不要分享 .env、data 或完整的设备连接地址。手动配置时管理密码至少 16 位，设备令牌至少 32 位，分别随机生成。

## 设备与桥接守护

宿主机运行桥接脚本连接本机 8000 端口的 `/ws/device?token=<DEVICE_TOKEN>`：

    sudo cp scripts/99-cellular-modems.rules /etc/udev/rules.d/
    sudo udevadm control --reload-rules && sudo udevadm trigger
    pip3 install websockets pyserial pyusb
    GATEWAY_URL=ws://127.0.0.1:8000 DEVICE_TOKEN=<.env中的DEVICE_TOKEN> python3 scripts/modem_bridge.py

若需单独查看或切换 DJI 4G 模块 USB 工作模式（写入 NVRAM，切换后自动重新枚举）：

    python3 scripts/dji_usb_mode.py status
    python3 scripts/dji_usb_mode.py rndis   # 1: USB 网卡模式
    python3 scripts/dji_usb_mode.py ecm     # 2: CDC-ECM
    python3 scripts/dji_usb_mode.py dji     # 0: 短信/AT 私有模式

代理和桥接程序应关闭含查询参数的访问日志。容器默认不直通 USB，未映射设备时串口列表可能为空。

设备以 `type` 字段区分 JSON 消息。下行 `at` 携带 `cmd`、`request_id` 与可选 `modem_id`，上行 `at_rx` 返回 `line`、`request_id` 与 `modem_id`。桥接端上线及重检时上报 `modem_inventory`，并周期上报各模组 `telemetry`。eSIM 写入与切换要求桥接端支持 `esim_lpa_download` 和 `esim_profile_toggle`，并在 90 秒内返回 `type` 为 `esim_result` 的回执（含 `request_id`、`ok`，写入成功须含真实 `iccid`）。上传升级包仅保存文件。

## 访问与维护

默认仅发布本机 8000 和 3080 端口。3080 用于本机 AdGuard Home，未对外发布 DNS。需要本机 HTTPS 时执行 docker compose --profile https up -d，并为 https://localhost 信任本机 Caddy CA。不要直接将管理端口暴露到公网。

升级前先停服并备份原部署的 data、.env 和证书目录。保留原包以便回退。启动新版本前确认端口无冲突，重新核对旧配置中的密码与设备令牌。停服使用 docker compose --profile https down。上线前请使用目标硬件核对设备鉴权、通话、短信及断线恢复。
