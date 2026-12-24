#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/opt/dji-4g-assistant"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  echo "请使用 sudo bash install_linux.sh 运行安装脚本。"
  exit 1
fi

echo "[1/3] 安装程序到 ${APP_DIR}..."
rm -rf "${APP_DIR}"
mkdir -p "${APP_DIR}"
cp -a "${SCRIPT_DIR}/." "${APP_DIR}/"
chmod +x "${APP_DIR}/dji-4g-assistant"

echo "[2/3] 安装桌面快捷方式..."
install -m 0644 "${SCRIPT_DIR}/dji-4g-assistant.desktop" /usr/share/applications/dji-4g-assistant.desktop

echo "[3/3] 配置 DJI 4G USB udev 规则..."
install -m 0644 "${SCRIPT_DIR}/99-dji-cellular.rules" /etc/udev/rules.d/99-dji-cellular.rules
udevadm control --reload-rules || true
udevadm trigger || true

echo "安装完成！可在应用菜单搜索「DJI 4G 助手」，或直接运行 ${APP_DIR}/dji-4g-assistant"
