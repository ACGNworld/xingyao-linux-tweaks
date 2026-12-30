#!/usr/bin/env bash
set -euo pipefail
[[ $EUID != 0 ]] || exit 1
systemctl --user disable --now xingyao.service
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/xingyao.service"
systemctl --user daemon-reload
sudo systemctl disable --now xingyao-charge.service
sudo systemctl disable --now xingyao-mode.socket
sudo rm -f /usr/local/libexec/xingyao-mode /etc/systemd/system/xingyao-mode.socket /etc/systemd/system/xingyao-mode@.service
sudo rm -f /usr/local/bin/xingyao-ctl /usr/local/libexec/xingyao-charge /etc/systemd/system/xingyao-charge.service
sudo systemctl daemon-reload
echo '已卸载。保留用户配置、限充记录与当前硬件状态。'
