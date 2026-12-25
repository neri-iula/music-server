#!/data/data/com.termux/files/usr/bin/bash
# Independently scheduled, append-only CSV synchronization. No playback changes.
set -euo pipefail
umask 077

state="$HOME/.local/state"
config="$HOME/.config/music-server/metrics-repository"
key="$HOME/.ssh/music-server-metrics"
source_csv="$state/availability.csv"
header='check_started,first_probe,last_probe,check_finished,maintenance_start,maintenance_end,http_initial,http_final,startup_exit_code'

mkdir -p "$state"
exec 9>"$state/music-server-metrics-sync.lock"
if ! flock -n 9; then
    echo "Another metrics sync is in progress; skipping."
    exit 75
fi

# Keep only the most recent attempt's log; no extra unbounded log to rotate.
exec > "$state/music-server-metrics-sync.last.log" 2>&1
work=""
cleanup() {
    local rc=$?
    if [[ -n "$work" ]]; then
        rm -rf -- "$work"
    fi
    printf '%s: Metrics sync finished (exit %s).\n' "$(date -Is)" "$rc"
    exit "$rc"
}
trap cleanup EXIT
fail() { echo "ERROR: $*" >&2; exit 1; }

printf '%s: Metrics sync started.\n' "$(date -Is)"
[[ -f "$config" && ! -L "$config" && -r "$config" ]] ||
    fail "Missing or unreadable metrics repository configuration."
repository=$(cat "$config")
[[ "$repository" =~ ^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9._-]*$ ]] ||
    fail "Set metrics-repository to the dedicated private repository (owner/name)."
[[ "${repository,,}" != */music-server && "${repository,,}" != */ai-workbench ]] ||
    fail "Use a separate private metrics-only repository."
[[ -f "$key" && ! -L "$key" && -r "$key" && -O "$key" ]] ||
    fail "Missing or invalid dedicated SSH key."
[[ "$(stat -c '%a' "$key")" = 600 || "$(stat -c '%a' "$key")" = 400 ]] ||
    fail "SSH key must have mode 600 or 400."

work=$(mktemp -d "$state/metrics-sync.XXXXXXXX")
snapshot="$work/snapshot.csv"
# Lock only for the local copy. Do not block monitoring while accessing GitHub.
if ! flock -w 20 "$state/music-server-monitor.lock" cp -- "$source_csv" "$snapshot"; then
    fail "Could not snapshot the availability CSV; check the source and monitor lock."
fi
IFS= read -r actual_header < "$snapshot" || fail "CSV header missing."
[[ "$actual_header" = "$header" ]] || fail "Unexpected CSV header."
[[ "$(wc -l < "$snapshot")" -ge 2 ]] || fail "No complete measurements."
[[ "$(tail -c 1 "$snapshot" | od -An -tu1 | tr -d '[:space:]')" = 10 ]] ||
    fail "CSV does not end in a newline; refusing incomplete snapshot."

# Ignore other SSH identities and never accept an unverified server host key.
export GIT_TERMINAL_PROMPT=0
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_SSH_COMMAND='ssh -F /dev/null -i "$HOME/.ssh/music-server-metrics" -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=15 -o ServerAliveInterval=10 -o ServerAliveCountMax=2'

# Fresh shallow checkout avoids stale local commits after network failures and
# includes any previous report commit. Push normally; never force-push.
checkout="$work/repository"
timeout 120 git -c core.hooksPath=/dev/null clone --depth 1 --single-branch \
    --branch main "git@github.com:$repository.git" "$checkout"
remote_csv="$checkout/availability.csv"
if [[ -e "$remote_csv" || -L "$remote_csv" ]]; then
    [[ -f "$remote_csv" && ! -L "$remote_csv" ]] || fail "Remote CSV is not a regular file."
    if cmp -s "$remote_csv" "$snapshot"; then
        echo "CSV is already current; no commit needed."
        exit 0
    fi
    old_bytes=$(wc -c < "$remote_csv")
    new_bytes=$(wc -c < "$snapshot")
    if (( new_bytes < old_bytes )) || ! cmp -s -n "$old_bytes" "$remote_csv" "$snapshot"; then
        fail "Local CSV is not an append-only continuation of the remote CSV; preserve both and investigate."
    fi
fi

cp -- "$snapshot" "$remote_csv"
git -C "$checkout" add -- availability.csv
git -C "$checkout" -c core.hooksPath=/dev/null -c commit.gpgsign=false \
    -c user.name="Music server metrics" -c user.email="metrics-sync@localhost" \
    commit -m "Update availability measurements"
timeout 120 git -C "$checkout" -c core.hooksPath=/dev/null push origin HEAD:main
echo "CSV uploaded successfully."
