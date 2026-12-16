#!/data/data/com.termux/files/usr/bin/bash

source "$HOME/.local/lib/music-server/common.sh" || exit 1

LOCKFILE="$LIFECYCLE_LOCK"

mkdir -p "$STATE_DIR" || exit 1

# Prevent shutdown during another lifecycle operation.
exec 8>"$LOCKFILE" || exit 1

flock -n -E 75 8
lock_status=$?

case "$lock_status" in
    0)
        ;;
    75)
        echo "Lifecycle operation already in progress. Try again."
        exit 75
        ;;
    *)
        echo "ERROR: Unable to acquire lifecycle lock."
        exit 1
        ;;
esac

# Prevent automatic recovery after an intentional shutdown.
date > "$MAINTENANCE" || exit 1
echo "Maintenance mode enabled."

if [ ! -f "$PIDFILE" ]; then
    echo "No PID file found. Server may already be stopped."
    exit 0
fi

LAUNCHER_PID=$(cat "$PIDFILE")

if ! [[ "$LAUNCHER_PID" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: Invalid PID file."
    exit 1
fi

if ! kill -0 "$LAUNCHER_PID" 2>/dev/null; then
    echo "Launcher is not running. Removing stale PID file."
    rm -f "$PIDFILE"
    termux-wake-unlock
    exit 0
fi

CMDLINE=$(tr '\0' ' ' < "/proc/$LAUNCHER_PID/cmdline" 2>/dev/null)

if ! is_expected_launcher "$CMDLINE"; then
    echo "ERROR: PID does not identify the expected music server."
    exit 1
fi

CHILD_PID=$(pgrep -P "$LAUNCHER_PID" | while read -r pid; do
    name=$(cat "/proc/$pid/comm" 2>/dev/null)
    if [ "$name" = "navidrome" ]; then
        echo "$pid"
        break
    fi
done)

if ! [[ "$CHILD_PID" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: Could not identify Navidrome child process."
    exit 1
fi

echo "Stopping Navidrome (PID $CHILD_PID)..."
kill -TERM "$CHILD_PID" || exit 1

for attempt in $(seq 1 20); do
    if ! kill -0 "$LAUNCHER_PID" 2>/dev/null; then
        rm -f "$PIDFILE"
        termux-wake-unlock
        echo "Music server stopped successfully."
        exit 0
    fi
    sleep 1
done

echo "ERROR: PRoot launcher did not exit within 20 seconds."
echo "PID file retained. Check processes manually."
exit 1
