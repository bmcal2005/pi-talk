#!/usr/bin/env bash
# Nova Pod control script.
#   ./nova.sh start      start Nova on the screen (in the background)
#   ./nova.sh stop       stop Nova
#   ./nova.sh restart    stop, then start (use after git pull)
#   ./nova.sh log        watch what Nova is printing (Ctrl+C to stop watching)
#   ./nova.sh autostart  make Nova start by itself every time the Pi turns on
#   ./nova.sh no-autostart   undo that
set -u
cd "$(dirname "$(readlink -f "$0")")"
DIR="$(pwd)"
LOG="$DIR/nova.log"
LOCK="/tmp/nova.lock"

run_loop() {
    # Only one Nova at a time, even if two autostart systems both start us.
    exec 9>"$LOCK"
    flock -n 9 || { echo "Nova is already running."; exit 0; }
    source "$DIR/.venv/bin/activate"
    # wait up to a minute for Wi-Fi so the weather and OpenAI connect on the first try
    for _ in $(seq 30); do
        ping -c1 -W1 api.openai.com >/dev/null 2>&1 && break
        sleep 2
    done
    while true; do
        echo "=== Nova starting $(date) ===" >>"$LOG"
        python "$DIR/nova_app.py" >>"$LOG" 2>&1
        [ -f /tmp/nova.stop ] && break       # stopped on purpose: don't restart
        echo "=== Nova exited, restarting in 5 s ===" >>"$LOG"
        sleep 5
    done
}

case "${1:-}" in
    run)   rm -f /tmp/nova.stop; run_loop ;;
    start)
        rm -f /tmp/nova.stop
        export DISPLAY="${DISPLAY:-:0}" XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
        nohup "$DIR/nova.sh" run >/dev/null 2>&1 &
        echo "Nova started. See what it's doing with: ./nova.sh log" ;;
    stop)
        touch /tmp/nova.stop
        pkill -f "nova.sh run" ; pkill -f "nova_app.py"
        echo "Nova stopped." ;;
    restart) "$0" stop; sleep 2; "$0" start ;;
    log)   tail -n 40 -f "$LOG" ;;
    autostart)
        mkdir -p ~/.config/autostart
        cat > ~/.config/autostart/nova.desktop <<DESK
[Desktop Entry]
Type=Application
Name=Nova Pod
Exec=$DIR/nova.sh run
X-GNOME-Autostart-enabled=true
DESK
        if [ -d ~/.config/labwc ] || command -v labwc >/dev/null; then
            mkdir -p ~/.config/labwc
            touch ~/.config/labwc/autostart
            grep -q "nova.sh run" ~/.config/labwc/autostart || echo "$DIR/nova.sh run &" >> ~/.config/labwc/autostart
        fi
        echo "Done. Nova will start by itself after the Pi boots to the desktop." ;;
    no-autostart)
        rm -f ~/.config/autostart/nova.desktop
        [ -f ~/.config/labwc/autostart ] && sed -i '/nova.sh run/d' ~/.config/labwc/autostart
        echo "Autostart removed." ;;
    *) sed -n '2,9p' "$0" ;;
esac
