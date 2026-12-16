#!/data/data/com.termux/files/usr/bin/bash
# Shared configuration and paths for Termux music server scripts.
# This file is sourced, not executed directly.

CONFIG_FILE="$HOME/.config/music-server/server.conf"

if [ ! -r "$CONFIG_FILE" ]; then
    echo "ERROR: Missing or unreadable music server config: $CONFIG_FILE" >&2
    return 1
fi

SDCARD_ROOT=""
SERVER_PORT=4533

# Only source a trusted, locally maintained configuration file.
source "$CONFIG_FILE" || return 1

SDCARD_ROOT="${SDCARD_ROOT%/}"
if [[ "$SDCARD_ROOT" != /* || "$SDCARD_ROOT" == *:* ||
      "$SDCARD_ROOT" == *$'\n'* ]]; then
    echo "ERROR: SDCARD_ROOT must be an absolute path without a colon or newline." >&2
    return 1
fi

if [ "$SDCARD_ROOT" = "/storage/YOUR-SDCARD-ID" ]; then
    echo "ERROR: Replace YOUR-SDCARD-ID in the local configuration." >&2
    return 1
fi

if ! [[ "$SERVER_PORT" =~ ^[1-9][0-9]{0,4}$ ]] ||
   (( SERVER_PORT > 65535 )); then
    echo "ERROR: SERVER_PORT must be an integer from 1 to 65535." >&2
    return 1
fi

MUSIC_PATH="$SDCARD_ROOT/Music"
BIND_SPEC="$SDCARD_ROOT:/media/microsd"
SERVER_URL="http://127.0.0.1:$SERVER_PORT/"

STATE_DIR="$HOME/.local/state"
PIDFILE="$HOME/navidrome.pid"
LIFECYCLE_LOCK="$STATE_DIR/music-server-lifecycle.lock"
MONITOR_LOCK="$STATE_DIR/music-server-monitor.lock"
MAINTENANCE="$STATE_DIR/music-server.maintenance"
LAST_RECOVERY="$STATE_DIR/music-server-last-recovery"
METRICS_FILE="$STATE_DIR/availability.csv"
START_SCRIPT="$HOME/.termux/boot/start-music-server.sh"

is_expected_launcher() {
    local cmdline="$1"
    [[ "$cmdline" == *"/usr/bin/proot"* &&
       "$cmdline" == *"--bind=$BIND_SPEC "* &&
       "$cmdline" == *"/usr/local/bin/navidrome --configfile /etc/navidrome/navidrome.toml"* ]]
}
