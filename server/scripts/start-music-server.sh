#!/data/data/com.termux/files/usr/bin/bash

source "$HOME/.local/lib/music-server/common.sh" || exit 1

LOG="$HOME/navidrome.log"
BOOT_LOG="$HOME/navidrome-boot.log"
LOCKFILE="$LIFECYCLE_LOCK"

MODE="${1:---boot}"

case "$MODE" in
    --boot|--resume|--watchdog)
        ;;
    *)
        echo "ERROR: Unknown startup mode: $MODE" >&2
        exit 1
        ;;
esac

mkdir -p "$STATE_DIR" || exit 1

exec >> "$BOOT_LOG" 2>&1

# Serialize startup and shutdown operations.
exec 8>"$LOCKFILE" || exit 1

flock -n -E 75 8
lock_status=$?

case "$lock_status" in
    0)
        ;;
    75)
        echo "$(date): Lifecycle operation already in progress."
        exit 75
        ;;
    *)
        echo "ERROR: Unable to acquire lifecycle lock."
        exit 1
        ;;
esac

# Only an explicit resume command clears maintenance mode.
if [ "$MODE" = "--resume" ]; then
    rm -f "$MAINTENANCE" || exit 1
elif [ -f "$MAINTENANCE" ]; then
    echo "$(date): Startup skipped: maintenance mode enabled."
    exit 75
fi

echo "===================================="
echo "Music server startup: $(date)"
echo "===================================="

termux-wake-lock

# Wait up to two minutes for the microSD card.
attempt=0
while [ ! -d "$MUSIC_PATH" ] && [ "$attempt" -lt 60 ]; do
    echo "Waiting for microSD card..."
    sleep 2
    attempt=$((attempt + 1))
done

if [ ! -d "$MUSIC_PATH" ]; then
    echo "ERROR: Music directory not accessible."
    exit 1
fi

echo "Music directory found."

# Check whether the PID file identifies our PRoot launcher.
if [ -f "$PIDFILE" ]; then
    old_pid=$(cat "$PIDFILE")
    cmdline=""

    if [[ "$old_pid" =~ ^[1-9][0-9]*$ ]] && kill -0 "$old_pid" 2>/dev/null; then
        if [ -r "/proc/$old_pid/cmdline" ]; then
            cmdline=$(tr '\0' ' ' < "/proc/$old_pid/cmdline")
        fi
    fi

    if is_expected_launcher "$cmdline"; then

        echo "Existing PRoot launcher found (PID $old_pid)."

        # Allow an existing server time to become ready.
        for attempt in $(seq 1 15); do
            status=$(curl --max-time 3 -sS -o /dev/null \
                -w '%{http_code}' "$SERVER_URL" 2>/dev/null)

            case "$status" in
                2[0-9][0-9]|3[0-9][0-9])
                    echo "Navidrome is already responding (HTTP $status)."
                    exit 0
                    ;;
            esac

            if ! kill -0 "$old_pid" 2>/dev/null; then
                echo "Existing launcher exited."
                break
            fi

            sleep 2
        done

        if kill -0 "$old_pid" 2>/dev/null; then
            echo "ERROR: Launcher exists but Navidrome is not responding."
            echo "Not starting another instance."
            exit 1
        fi
    fi

    echo "Removing stale or invalid PID file."
    rm -f "$PIDFILE"
fi

# Refuse to start if another Navidrome process exists,
# even if the PID file is missing or invalid.
pgrep -f '(^|[[:space:]])/usr/local/bin/navidrome([[:space:]]|$)' \
    > /dev/null 2>&1
process_status=$?

case "$process_status" in
    0)
        echo "ERROR: A Navidrome process already exists."
        echo "Refusing to launch a duplicate instance."
        exit 1
        ;;
    1)
        ;;
    *)
        echo "ERROR: Unable to check for Navidrome processes."
        exit 1
        ;;
esac

# Refuse startup if an existing service responds on the port.
status=$(curl --max-time 5 -sS -o /dev/null \
    -w '%{http_code}' "$SERVER_URL" 2>/dev/null)

case "$status" in
    000|"")
        ;;
    *)
        echo "ERROR: HTTP service already responds (HTTP $status)."
        echo "Refusing to start another instance."
        exit 1
        ;;
esac

# Limit automatic recovery to one launch attempt per hour.
if [ "$MODE" = "--watchdog" ]; then
    now=$(date +%s)
    last=$(cat "$LAST_RECOVERY" 2>/dev/null)

    if [[ "$last" =~ ^[1-9][0-9]{0,10}$ ]] &&
       (( now >= last && now - last < 3600 )); then
        echo "$(date): Automatic recovery cooldown active."
        exit 75
    fi

    printf '%s\n' "$now" > "$LAST_RECOVERY" || exit 1
    echo "$(date): Automatic recovery attempt."
fi

# Start Navidrome inside Debian with the microSD mounted.
nohup proot-distro login debian \
    --bind="$BIND_SPEC" \
    -- /usr/local/bin/navidrome \
    --configfile /etc/navidrome/navidrome.toml \
    >> "$LOG" 2>&1 < /dev/null 8>&- &

server_pid=$!
echo "$server_pid" > "$PIDFILE"

echo "Started PRoot launcher (PID $server_pid)."

# Try up to 15 readiness probes (2-second sleep plus curl timeout).
for attempt in $(seq 1 15); do
    sleep 2

    if ! kill -0 "$server_pid" 2>/dev/null; then
        echo "ERROR: PRoot launcher exited."
        rm -f "$PIDFILE"
        exit 1
    fi

    status=$(curl --max-time 3 -sS -o /dev/null \
        -w '%{http_code}' "$SERVER_URL" 2>/dev/null)

    case "$status" in
        2[0-9][0-9]|3[0-9][0-9])
            echo "Navidrome is ready (HTTP $status)."
            exit 0
            ;;
    esac
done

echo "ERROR: Navidrome did not respond after 15 readiness probes."
echo "Check $LOG."
exit 1
