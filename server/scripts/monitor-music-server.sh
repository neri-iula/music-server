#!/data/data/com.termux/files/usr/bin/bash

source "$HOME/.local/lib/music-server/common.sh" || exit 1

mkdir -p "$STATE_DIR" || exit 1

# Prevent overlapping monitoring executions.
LOCKFILE="$MONITOR_LOCK"

exec 9>"$LOCKFILE" || exit 1

flock -n -E 75 9
lock_status=$?

case "$lock_status" in
    0)
        # Lock acquired; continue monitoring.
        ;;
    75)
        # Another monitoring instance is already running.
        exit 0
        ;;
    *)
        echo "ERROR: Unable to acquire monitoring lock." >&2
        exit 1
        ;;
esac

LOG="$HOME/monitor.log"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG"
}

# Distinguish intentional downtime from unexpected failures.
service_problem() {
    if [ -f "$MAINTENANCE" ]; then
        log "INFO: Maintenance: $*"
    else
        log "ERROR: $*"
    fi
}

# Initialize availability measurements.
CHECK_STARTED=$(date +%s)
FIRST_PROBE=""
LAST_PROBE=""
LAST_HTTP_STATUS=""
STARTUP_EXIT_CODE="none"

MAINTENANCE_START=0

if [ -f "$MAINTENANCE" ]; then
    MAINTENANCE_START=1
fi

log "Monitoring check started."

# Check microSD music directory
if [ -d "$MUSIC_PATH" ]; then
    log "OK: Music directory is accessible."
else
    log "ERROR: Music directory is not accessible."
fi

# Check the PRoot launcher and Navidrome process
if [ ! -f "$PIDFILE" ]; then
    service_problem "Server PID file is missing."
else
    LAUNCHER_PID=$(cat "$PIDFILE")
    CMDLINE=""

    if [[ "$LAUNCHER_PID" =~ ^[1-9][0-9]*$ ]] &&
       kill -0 "$LAUNCHER_PID" 2>/dev/null; then
        CMDLINE=$(tr '\0' ' ' < "/proc/$LAUNCHER_PID/cmdline" 2>/dev/null)
    fi

    if is_expected_launcher "$CMDLINE"; then

        NAVIDROME_PID=""

        for child in $(pgrep -P "$LAUNCHER_PID"); do
            if [ "$(cat "/proc/$child/comm" 2>/dev/null)" = "navidrome" ]; then
                NAVIDROME_PID="$child"
                break
            fi
        done

        if [ -n "$NAVIDROME_PID" ]; then
            log "OK: Navidrome process is running (PID $NAVIDROME_PID)."
        else
            service_problem "Navidrome process was not found."
        fi
    else
        service_problem "PID file does not identify the expected PRoot launcher."
    fi
fi

# Check the HTTP endpoint
HTTP_STATUS=$(curl --max-time 5 -sS -o /dev/null \
    -w '%{http_code}' "$SERVER_URL" 2>/dev/null)

FIRST_PROBE=$(date +%s)
LAST_PROBE="$FIRST_PROBE"
LAST_HTTP_STATUS="$HTTP_STATUS"

case "$HTTP_STATUS" in
    2[0-9][0-9]|3[0-9][0-9])
        log "OK: Navidrome HTTP endpoint responded (HTTP $HTTP_STATUS)."
        ;;
    *)
        service_problem "Navidrome HTTP endpoint did not respond correctly (HTTP ${HTTP_STATUS:-none})."
        ;;
esac

# Check available storage
for PATH_TO_CHECK in "$HOME" "$SDCARD_ROOT"; do
    df -P -k "$PATH_TO_CHECK" | awk -v path="$PATH_TO_CHECK" '
        NR == 2 {
            available = $4
            used = $5
            sub(/%/, "", used)

            if (used >= 95)
                printf "CRITICAL: %s storage is %s%% used (%s KB available).\n", path, used, available
            else if (used >= 90)
                printf "WARNING: %s storage is %s%% used (%s KB available).\n", path, used, available
            else
                printf "OK: %s storage is %s%% used (%s KB available).\n", path, used, available
        }
    ' | while IFS= read -r message; do
        log "$message"
    done
done

# Attempt automatic recovery only when appropriate.
if [ -f "$MAINTENANCE" ]; then
    log "INFO: Maintenance mode enabled. Automatic recovery disabled."

elif [ ! -d "$MUSIC_PATH" ]; then
    log "WARNING: Recovery skipped because music storage is unavailable."

elif [[ "$HTTP_STATUS" = "000" || -z "$HTTP_STATUS" ]]; then
    log "WARNING: Server unavailable. Confirming failure."

    sleep 5

    RETRY_STATUS=$(curl --max-time 5 -sS -o /dev/null \
        -w '%{http_code}' "$SERVER_URL" 2>/dev/null)

    LAST_PROBE=$(date +%s)
    LAST_HTTP_STATUS="$RETRY_STATUS"

    case "$RETRY_STATUS" in
        2[0-9][0-9]|3[0-9][0-9])
            log "OK: Server responded on second attempt."
            ;;

        000|"")
            log "WARNING: Server failure confirmed."
            log "INFO: Requesting automatic recovery."

            "$START_SCRIPT" --watchdog 9>&-
            recovery_status=$?

            STARTUP_EXIT_CODE="$recovery_status"

            case "$recovery_status" in
                0)
                    log "INFO: Startup script completed successfully."
                    ;;
                75)
                    log "INFO: Recovery deferred (lock, maintenance or cooldown)."
                    ;;
                *)
                    log "ERROR: Automatic recovery failed. Check navidrome-boot.log."
                    ;;
            esac

            FINAL_STATUS=$(curl --max-time 5 -sS -o /dev/null \
                -w '%{http_code}' "$SERVER_URL" 2>/dev/null)

            LAST_PROBE=$(date +%s)
            LAST_HTTP_STATUS="$FINAL_STATUS"

            case "$FINAL_STATUS" in
                2[0-9][0-9]|3[0-9][0-9])
                    log "OK: Server availability restored (HTTP $FINAL_STATUS)."
                    ;;
                *)
                    log "WARNING: Server remains unavailable."
                    ;;
            esac
            ;;

        *)
            log "WARNING: HTTP service responds with $RETRY_STATUS. No automatic restart."
            ;;
    esac
fi

# Record the final monitoring state.
CHECK_FINISHED=$(date +%s)

MAINTENANCE_END=0

if [ -f "$MAINTENANCE" ]; then
    MAINTENANCE_END=1
fi

# Append one structured measurement to the CSV file.
record_availability() (
    umask 077

    # Create the CSV header if the file is new or empty.
    if [ ! -s "$METRICS_FILE" ]; then
        printf '%s\n' \
            "check_started,first_probe,last_probe,check_finished,maintenance_start,maintenance_end,http_initial,http_final,startup_exit_code" \
            >> "$METRICS_FILE" || exit 1
    fi

    printf '%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
        "$CHECK_STARTED" \
        "$FIRST_PROBE" \
        "$LAST_PROBE" \
        "$CHECK_FINISHED" \
        "$MAINTENANCE_START" \
        "$MAINTENANCE_END" \
        "${HTTP_STATUS:-unknown}" \
        "${LAST_HTTP_STATUS:-unknown}" \
        "$STARTUP_EXIT_CODE" \
        >> "$METRICS_FILE"
)

if record_availability; then
    log "INFO: Availability measurement recorded."
else
    log "WARNING: Could not record availability measurement."
fi

log "Monitoring check finished."

# Rotate logs if they exceed configured size limits.
if ! logrotate \
    -s "$HOME/.local/state/logrotate.status" \
    "$HOME/.config/logrotate.conf"; then
    log "WARNING: Log rotation encountered an error."
fi

# Optional outbound reporting; local work above must finish first.
# Read a data-only private file. Never source it or put ping URLs in curl argv.
report_healthchecks() (
    set +x
    local config="$HOME/.config/music-server/healthchecks.conf"
    local heartbeat_url="" navidrome_url="" line permissions
    local seen_heartbeat=0 seen_navidrome=0
    local url_pattern='^https://hc-ping\.com/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'

    # Missing configuration is the normal, disabled state.
    if [[ ! -e "$config" && ! -L "$config" ]]; then
        return 0
    fi

    permissions=$(stat -c '%a' "$config" 2>/dev/null)
    if [[ ! -f "$config" || -L "$config" || ! -O "$config" ||
          ! -r "$config" || ( "$permissions" != 600 && "$permissions" != 400 ) ]]; then
        log "WARNING: Healthchecks configuration must be a private regular file owned by the Termux user (mode 600 or 400)."
        return 0
    fi

    while IFS= read -r line || [[ -n "$line" ]]; do
        case "$line" in
            ""|\#*) ;;
            HEARTBEAT_URL=*)
                if (( seen_heartbeat )); then
                    log "WARNING: Duplicate Healthchecks heartbeat setting; reporting skipped."
                    return 0
                fi
                seen_heartbeat=1
                heartbeat_url=${line#HEARTBEAT_URL=}
                ;;
            NAVIDROME_URL=*)
                if (( seen_navidrome )); then
                    log "WARNING: Duplicate Healthchecks Navidrome setting; reporting skipped."
                    return 0
                fi
                seen_navidrome=1
                navidrome_url=${line#NAVIDROME_URL=}
                ;;
            *)
                log "WARNING: Invalid Healthchecks configuration line; reporting skipped."
                return 0
                ;;
        esac
    done < "$config"

    if [[ ( -n "$heartbeat_url" && ! "$heartbeat_url" =~ $url_pattern ) ||
          ( -n "$navidrome_url" && ! "$navidrome_url" =~ $url_pattern ) ||
          ( -n "$heartbeat_url" && "$heartbeat_url" == "$navidrome_url" ) ]]; then
        log "WARNING: Healthchecks requires distinct HTTPS UUID ping URLs; reporting skipped."
        return 0
    fi

    send_ping() {
        local label="$1" url="$2" response

        # Do not follow redirects, load .curlrc, print the response, or pass
        # the secret URL on the command line. Send an empty POST over HTTPS.
        # Healthchecks can also return HTTP 200 for an ignored/unknown ping,
        # so check the response body instead of trusting the status alone.
        if response=$(printf 'url = "%s"\n' "$url" |
            curl --disable --config - --proto '=https' \
                --connect-timeout 4 --max-time 8 --silent --fail \
                --data '' --write-out '\n%{http_code}' 2>/dev/null) &&
            [[ "$response" == $'OK\n200' || "$response" == $'OK\n\n200' ]]; then
            log "INFO: Healthchecks $label signal accepted."
        else
            log "WARNING: Healthchecks $label signal not confirmed."
        fi
    }

    if [[ -n "$heartbeat_url" ]]; then
        send_ping "monitor heartbeat" "$heartbeat_url"
    fi

    if [[ -n "$navidrome_url" ]]; then
        # This check expresses the expected operating policy, not continuous
        # playback availability. Planned maintenance is an expected state.
        if [[ "$MAINTENANCE_START" == 1 || "$MAINTENANCE_END" == 1 || -f "$MAINTENANCE" ]]; then
            send_ping "Navidrome policy (maintenance)" "$navidrome_url"
        else
            case "$LAST_HTTP_STATUS" in
                2[0-9][0-9]|3[0-9][0-9])
                    send_ping "Navidrome policy (healthy)" "$navidrome_url"
                    ;;
                *)
                    send_ping "Navidrome policy (failure)" "$navidrome_url/fail"
                    ;;
            esac
        fi
    fi
    return 0
)

report_healthchecks || log "WARNING: Healthchecks reporting encountered an error."
