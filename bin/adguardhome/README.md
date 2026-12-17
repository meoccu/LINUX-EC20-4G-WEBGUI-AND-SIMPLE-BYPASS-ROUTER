# 可选的 AdGuard Home 安装包

请从 [AdGuard Home 官方发布页](https://github.com/AdguardTeam/AdGuardHome/releases) 获取目标 Linux 架构对应的压缩包，核对发布方提供的校验值。仅将所需架构的一个文件放入本目录，保留文件名 AdGuardHome_linux_amd64.tar.gz 或 AdGuardHome_linux_arm64.tar.gz。不要解压或提交到 Git。

在仓库根目录重新执行 docker compose up -d --build，然后在 DNS 设置中启动服务。已有的持久化安装优先于安装包。AdGuard Home 适用其自身的许可证。
