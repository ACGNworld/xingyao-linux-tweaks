#!/bin/bash
set -eu
bin="$HOME/.local/bin/xy-audio"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
case ${1:-} in
  install)
    mkdir -p "$apps"
    install -Dm755 "$(dirname "$0")/xy-audio" "$bin"
    ;;
  remove)
    rm -f "$bin" "$apps"/xy-{headphones,speaker,hdmi}.desktop
    exit 0
    ;;
  *) echo "用法：bash audio/shortcuts.sh install | remove" >&2; exit 2 ;;
esac

shortcut() {
  cat > "$apps/xy-$1.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=切换到$2
Exec="$bin" $3
Icon=$4
Categories=AudioVideo;Audio;
EOF
}
shortcut headphones 有线耳机 hp audio-headphones
shortcut speaker 内置扬声器 speaker audio-speakers
shortcut hdmi 显示器音频 hdmi video-display
