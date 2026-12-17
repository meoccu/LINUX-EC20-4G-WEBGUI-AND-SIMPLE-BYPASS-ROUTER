# EC20 网关 3.2.0

砂糖橘猫 · https://www.qwq.cool · info@limecn.com

## 使用许可

**源码公开，仅限部署者本人非商业使用。** 允许个人修改后自用。禁止商用、组织内部使用、代部署、共享服务及对外提供接口。详见 [个人非商业使用许可协议](LICENSE)。第三方组件按各自许可使用。

## 功能与部署条件

用于在 Linux 主机上管理 EC20 的电话、短信、SIM 卡和网络设置。旁路由部分提供 DNS、端口转发等配置入口，实际执行能力取决于主机和桥接程序。

- **硬件接入**　需要单独的硬件桥接程序。仅启动网页服务无法驱动 EC20，设备未连接时不会生成虚构的信号或通话记录。
- **可选 DNS 服务**　仓库不分发 AdGuard Home 二进制文件。需要该功能时，请在构建前按照 [安装说明](bin/adguardhome/README.md) 放置官方压缩包。
- **验证范围**　已完成应用层本地检查，尚未完成 Docker 和真实 EC20 联调。

## 首次部署

使用 Linux amd64 或 arm64、Docker Compose v2 和 Python 3。在解压后的项目目录执行以下命令。构建时需要联网下载基础镜像和软件依赖。

    python3 scripts/init_env.py
    docker compose config --quiet
    docker compose up -d --build
    docker compose ps

在本机打开 http://127.0.0.1:8000 ，使用 .env 中的 ADMIN_PASSWORD 登录。脚本不会覆盖现有 .env。请限制文件权限，不要分享 .env、data 或完整的设备连接地址。手动配置时管理密码至少 16 位，设备令牌至少 32 位，分别随机生成。

## 设备

本包提供网关服务，需另配兼容的 EC20 硬件桥接程序。宿主机桥接程序使用 /ws/device 路径和 token 查询参数连接本机 8000 端口，参数值来自 DEVICE_TOKEN。代理和桥接程序应关闭含查询参数的访问日志。连接后在设置中重新检测外设。容器默认不直通 USB。未映射设备时串口列表可能为空。

设备以 type 字段区分 JSON 消息。下行 at 使用 cmd，上行 at_rx 使用 line，以 OK 或 ERROR 结束。信号数据通过 telemetry 上报。eSIM 写入与切换要求桥接端支持 esim_lpa_download 和 esim_profile_toggle，并在 90 秒内返回 type 为 esim_result 的消息，包含原请求的 request_id 和布尔值 ok。写入成功还须返回真实 iccid 字符串，可附 carrier。旧版桥接端未实现回执时请勿发起写入。超时先核对卡片，避免重复操作。上传升级包仅保存文件。

## 访问与维护

默认仅发布本机 8000 和 3080 端口。3080 用于本机 AdGuard Home，未对外发布 DNS。需要本机 HTTPS 时执行 docker compose --profile https up -d，并为 https://localhost 信任本机 Caddy CA。不要直接将管理端口暴露到公网。

升级前先停服并备份原部署的 data、.env 和证书目录。保留原包以便回退。启动新版本前确认端口无冲突，重新核对旧配置中的密码与设备令牌。停服使用 docker compose --profile https down。上线前请使用目标硬件核对设备鉴权、通话、短信及断线恢复。
