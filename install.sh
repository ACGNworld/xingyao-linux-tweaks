#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID != 0 ]] || { echo '请以桌面用户运行，安装时会调用 sudo'; exit 1; }
[[ $(cat /sys/class/dmi/id/board_name) == 'XINGYAO Series-P916F-PTL' ]] || exit 1
export PATH="$HOME/.cargo/bin:$PATH"
cargo build --locked --release
sudo install -D -m755 target/release/xingyao-ctl /usr/local/bin/xingyao-ctl
sudo install -D -m755 target/release/xingyao-charge /usr/local/libexec/xingyao-charge
sudo install -D -m755 target/release/xingyao-mode /usr/local/libexec/xingyao-mode
sudo install -Dm644 systemd/xingyao-mode@.service /etc/systemd/system/xingyao-mode@.service
sed "s/@UID@/$(id -u)/" systemd/xingyao-mode.socket | sudo tee /etc/systemd/system/xingyao-mode.socket >/dev/null
sudo install -D -m644 systemd/xingyao-charge.service /etc/systemd/system/xingyao-charge.service
sudo systemctl daemon-reload
sudo systemctl enable --now xingyao-mode.socket
sudo systemctl enable xingyao-charge.service
install -Dm644 systemd/xingyao.service "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/xingyao.service"
systemctl --user daemon-reload
systemctl --user enable xingyao.service
systemctl --user restart xingyao.service
