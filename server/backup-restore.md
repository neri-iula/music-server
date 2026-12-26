# Manual backup and restoration

[Project overview](../README.md) · [Initial setup](../docs/setup.md) · [Server operations](README.md) · [Private metrics synchronization](metrics-sync.md)

This is a manual recovery procedure for the reference personal deployment.
Create an off-device backup after the initial deployment is complete and after
significant updates. It is not a new periodic job or a complete Android/Termux
system image.

Validation status: the procedure has been prepared and archive handling and CSV
recovery logic checked offline. An encrypted off-device backup and a complete
restoration on Android have not yet been exercised. Do not restore over a
functioning server merely to test this procedure.

## What to preserve

| Data | Treatment |
|---|---|
| Navidrome database, artwork and plugins | Back up the entire Navidrome data directory except the regenerable cache, while Navidrome is stopped. |
| Navidrome configuration | Include the actual `/etc/navidrome` directory. |
| Local Termux configuration | Include server configuration, logrotate configuration and, if enabled, Healthchecks and metrics destination configuration. |
| Availability CSV | Include a point-in-time fallback. The private metrics repository normally has a newer copy. |
| Music files | Maintain a separate manually updated copy on Fedora. |
| Scripts and templates | Reinstall from the reviewed/tagged public source repository rather than duplicating them in the backup. |
| SSH deploy private key, account tokens, temporary locks, PID files, caches and logs | Exclude. Generate a new deploy key if recovering from a lost device. |
| Android apps, Termux packages and Debian root filesystem | Reinstall from the setup guide. Record versions for reference. |

The archive includes database contents and may include credentials or secret
Healthchecks URLs. Encrypt it before transferring it through Android shared
storage. The only additional utility is
[age](https://github.com/FiloSottile/age), used manually on the phone and
workstation; no daemon or running service is needed. The ciphertext is
authenticated by age. A SHA-256 checksum also allows the transfer to be checked.

Keep the passphrase in a password manager independently of the phone. Do not put
it in a command, shared storage, Git, chat or the archive. Losing the passphrase
makes the backup unusable. Never commit either the archive or real data to the
public source project or exchange repository.

All command blocks below assume Bash (on Fedora, start `bash` first if using
Fish). Read each stage and stop on unexpected output. The restored data must be
compatible with the installed Navidrome version. Prefer the version used when
the archive was created, then follow the usual upgrade procedure.

## 1. Prepare the backup

On Fedora, verify the music copy and make a private destination outside all Git
working trees:

```bash
install -d -m 700 "$HOME/Backups/music-server"
sudo dnf install age
```

On Termux, install age from the normal package repository if needed:

```bash
command -v age || pkg install age
age --version
df -h "$HOME"
```

If Termux has dependency problems or needs broad upgrades, resolve those
separately before proceeding. Do not fall back to an unencrypted transfer.
Ensure that the phone is unlocked and the ADB connection is authorized. The
backup should take little space compared with the music collection, but retain
sufficient free storage for temporary copies.

On Fedora, confirm the local project is at the reviewed release or commit
actually deployed on the device:

```bash
git -C "$HOME/Projects/music-server" status --short
git -C "$HOME/Projects/music-server" rev-parse HEAD
```

Record that revision together with the backup on Fedora after transfer.

## 2. Capture consistent state on the A12

Use Termux. Gracefully stop Navidrome, which enables maintenance mode:

```bash
"$HOME/bin/stop-music-server.sh"
echo "Stop exit status: $?"
curl --max-time 5 -s -o /dev/null -w 'HTTP status: %{http_code}\n' \
    http://127.0.0.1:4533/
pgrep -af '(^|[[:space:]])/usr/local/bin/navidrome([[:space:]]|$)'
```

Only continue if the stop succeeds, the endpoint is unavailable (HTTP 000), and
no matching Navidrome process remains. Adjust the port if necessary. Do not
start a second server or copy the database while a writer is active. The monitor
may continue checking in maintenance mode; it is not necessary to cancel either
scheduled job for this short backup. Do not reboot or manually resume Navidrome
while capturing its data.

Create a new private staging directory. The following block stops at an error;
if it fails, do not transfer the result.

```bash
stage=$(mktemp -d "$HOME/music-server-final-backup.XXXXXXXX")
(
    set -e
    umask 077

    : "${stage:?Missing staging directory}"
    mkdir -p "$stage/termux/config"
    cp -p "$HOME/.config/music-server/server.conf" \
        "$stage/termux/config/"
    cp -p "$HOME/.config/logrotate.conf" "$stage/termux/config/"
    for name in healthchecks.conf metrics-repository; do
        if [ -f "$HOME/.config/music-server/$name" ]; then
            cp -p "$HOME/.config/music-server/$name" "$stage/termux/config/"
        fi
    done

    flock -w 20 "$HOME/.local/state/music-server-monitor.lock" \
        cp "$HOME/.local/state/availability.csv" \
           "$stage/termux/availability.csv"

    proot-distro login debian -- tar \
        -C / --exclude='var/lib/navidrome/cache' -czf - \
        etc/navidrome var/lib/navidrome > "$stage/navidrome.tar.gz"

    tar -tzf "$stage/navidrome.tar.gz" > "$stage/navidrome-files.txt"
    grep -Fxq 'var/lib/navidrome/navidrome.db' "$stage/navidrome-files.txt"
    grep -Fxq 'etc/navidrome/navidrome.toml' "$stage/navidrome-files.txt"

    {
        date -Is
        proot-distro login debian -- /usr/local/bin/navidrome --version
        proot-distro login debian -- cat /etc/os-release
        dpkg-query -W proot proot-distro termux-api logrotate openssh git age
    } > "$stage/versions.txt"

    tar -C "$stage" -cf "$stage/payload.tar" \
        navidrome.tar.gz termux versions.txt

    echo "Snapshot ready"
)
```

If the capture fails, preserve the staging directory for investigation and
resume the existing server once the capture command has exited and no backup
process remains. Do not copy an unsuccessful snapshot.

The backup intentionally retains any SQLite WAL or related database files
present at shutdown, rather than selectively copying a database that might
depend on them. Artwork and plugins are retained; caches can be rebuilt. If your
deployment uses different Navidrome data/configuration paths, adapt the capture
and restore commands together before use.

Once the snapshot is ready, resume normal operation immediately:

```bash
"$HOME/.termux/boot/start-music-server.sh" --resume
echo "Startup exit status: $?"
curl --max-time 5 -sS -o /dev/null -w 'HTTP status: %{http_code}\n'     http://127.0.0.1:4533/
```

Verify playback. The archive is a snapshot from the previous shutdown;
subsequent activity will not alter it.

## 3. Encrypt and transfer to Fedora

Still in Termux, reuse the existing `stage` variable:

```bash
backup_name="music-server-$(date +%Y%m%d-%H%M%S).tar.age"
age -p -o "$stage/$backup_name" "$stage/payload.tar"
```

Enter a strong, unique passphrase and keep it in your password manager. Do not
continue if encryption fails. Transfer only the encrypted file:

The inner listing should contain `navidrome.tar.gz`, the `termux/` settings and
CSV, and `versions.txt`. Verify decryption before copying:

```bash
(
    set -o pipefail
    age -d "$stage/$backup_name" | tar -tf -
) && cp "$stage/$backup_name" "/sdcard/Download/$backup_name" &&
sha256sum "/sdcard/Download/$backup_name"
echo "Backup filename: $backup_name"
```

On Fedora, replace BACKUP_FILENAME below with the exact printed name:

```bash
backup_name='BACKUP_FILENAME'
destination="$HOME/Backups/music-server/$backup_name"
test ! -e "$destination" && adb pull "/sdcard/Download/$backup_name" "$destination"
sha256sum "$destination"
chmod 600 "$destination"
```

Compare the two SHA-256 values exactly. Do not delete the staged backup until
the transfer and the verification below have succeeded.

## 4. Verify recoverability without modifying the server

On Fedora, in the same Bash session:

```bash
(
    set -euo pipefail
    umask 077
    verify=$(mktemp -d "$HOME/Backups/music-server/verify.XXXXXXXX")
    echo "Private verification directory: $verify"

    age -d "$destination" | tar --no-same-owner -xf - -C "$verify"
    mkdir "$verify/navidrome"
    tar --no-same-owner -xzf "$verify/navidrome.tar.gz" -C "$verify/navidrome"

    # Check the copied database with Python's standard-library SQLite.
    # This opens only the disposable extracted copy, never the live DB.
    python3 - "$verify/navidrome/var/lib/navidrome/navidrome.db" <<'PY'
import sqlite3
import sys
from pathlib import Path

db = Path(sys.argv[1])
if not db.is_file():
    raise SystemExit("Missing Navidrome database")
with sqlite3.connect(str(db)) as conn:
    result = conn.execute("PRAGMA quick_check").fetchall()
if result != [("ok",)]:
    raise SystemExit("SQLite quick_check failed")
print("SQLite quick_check: OK")
PY
    test -s "$verify/navidrome/etc/navidrome/navidrome.toml"
    test -s "$verify/termux/config/server.conf"
    test -s "$verify/termux/availability.csv"
    echo "Archive, configuration and database verification passed"

    # Only disposable decrypted verification files are removed.
    rm -r -- "$verify"
)
```

The test confirms the encrypted archive can be decrypted, extracted and its
copied database can be opened and checked. It does not prove that a complete
future Android rebuild will succeed. It does not expose database contents or
touch the working Navidrome installation. If any check fails, preserve the
encrypted backup and investigate privately; delete the temporary plaintext
verification directory only when no longer needed.

After successful verification:

```bash
(cd "$HOME/Backups/music-server" && sha256sum "$backup_name" > "$backup_name.sha256")
git -C "$HOME/Projects/music-server" rev-parse HEAD > "$destination.source-revision"
```

Keep these files, the encrypted backup, and the separate music copy on Fedora.
The checksum sidecar detects accidental changes; it is not a digital signature.
The encrypted archive should remain outside Git.

On Termux, only after confirming the verified Fedora copy, remove the temporary
encrypted transfer file and private staging directory. Check the displayed paths
before deleting:

```bash
printf '%s\n' "/sdcard/Download/$backup_name" "$stage"
```

If they are precisely the transfer and staging paths you created:

```bash
rm -- "/sdcard/Download/$backup_name"
rm -r -- "$stage"
```

Remember that deletion is not guaranteed secure erasure on flash storage. No
plaintext archive was copied to shared storage.

## 5. Restoration (only when recovery is actually needed)

Do not perform these steps on the production server to test the guide.

### Prepare a compatible deployment

For a replacement installation, follow [initial setup](../docs/setup.md) to
install compatible Termux apps, PRoot-Distro, Debian, FFmpeg and Navidrome. Use
the release recorded beside the backup and install Navidrome at the documented
path. Keep the service stopped and do not install/enable its scheduled jobs
until state is restored. Do not create a replacement administrator account or
scan an empty music library in advance.

Restore the music manually from the separate Fedora copy to a card with the same
library layout. The Android storage identifier may differ, but the Debian bind
mount should still expose `/media/microsd/Music`.

For an existing deployment being repaired, create a new backup of its current
state first if possible. Use the existing stop script and confirm that no
Navidrome process remains. Temporarily suspend jobs 4533 and 4534 only during
restoration (see the [operations guide](README.md) and
[metrics guide](metrics-sync.md)), wait for any active check/sync to finish, and
pause external checks if the interruption will be prolonged.

On a fresh installation, create the state directory and maintenance marker
before installing the boot script, so boot or watchdog activity cannot start the
service before restoration finishes:

```bash
install -d -m 700 "$HOME/.local/state"
date > "$HOME/.local/state/music-server.maintenance"
```

### Transfer and decrypt privately

On Fedora, verify the saved checksum and push only the encrypted backup:

```bash
cd "$HOME/Backups/music-server"
backup_name='BACKUP_FILENAME'
sha256sum -c "$backup_name.sha256" &&
    adb push "$backup_name" "/sdcard/Download/$backup_name"
```

On Termux, compare the SHA-256 checksum with the saved checksum, install age if
necessary, and decrypt into a new private directory:

```bash
backup_name='BACKUP_FILENAME'
sha256sum "/sdcard/Download/$backup_name"
restore=$(mktemp -d "$HOME/music-server-restore.XXXXXXXX")
(
    set -euo pipefail
    umask 077
    age -d "/sdcard/Download/$backup_name" | tar -xf - -C "$restore"
    tar -tzf "$restore/navidrome.tar.gz" >/dev/null
)
```

Continue only after successful decryption and validation. Ensure that `restore`
identifies this exact private recovery directory.

### Restore Navidrome data and configuration

The following changes are deliberately restricted to the two Navidrome
directories. Verify that Navidrome is stopped and no scheduled recovery can
launch it. Existing directories are moved aside to a private Debian rollback
directory; the backed-up database is never overlaid on another database or its
WAL files.

```bash
proot-distro login debian -- bash -c '
    set -e
    umask 077
    rollback=$(mktemp -d /var/lib/navidrome-before-restore.XXXXXXXX)
    printf "Rollback directory: %s\n" "$rollback" >&2
    if [ -d /var/lib/navidrome ]; then
        mv /var/lib/navidrome "$rollback/data"
    fi
    if [ -d /etc/navidrome ]; then
        mv /etc/navidrome "$rollback/config"
    fi
    tar -xzpf - -C /
    test -s /var/lib/navidrome/navidrome.db
    test -s /etc/navidrome/navidrome.toml
' < "$restore/navidrome.tar.gz"
```

If this fails, keep maintenance enabled and retain the rollback directory. Do
not start Navidrome or delete either copy. To roll back, move the partially
restored directories aside and move the saved `data` and `config` directories
back to their original locations. Only remove rollback data after all recovery
checks succeed.

### Restore local settings and deploy scripts

Reinstall the scripts and shared helper from the recorded reviewed revision
using the [server deployment guide](README.md). Defer starting the server and
scheduling monitoring until the remaining steps are complete.

Save any existing local settings privately before replacing them. Install the
backed-up settings with restrictive permissions:

```bash
install -d -m 700 "$HOME/.config/music-server"
install -m 600 "$restore/termux/config/server.conf"     "$HOME/.config/music-server/server.conf"
for name in healthchecks.conf metrics-repository; do
    if [ -f "$restore/termux/config/$name" ]; then
        install -m 600 "$restore/termux/config/$name"             "$HOME/.config/music-server/$name"
    fi
done
```

Review `server.conf` locally and edit `SDCARD_ROOT` to match the actual card.
Verify the configured port and bind path against the recovered Navidrome
configuration. Render logrotate from the reviewed template for the actual Termux
home, comparing the archived config privately if it had local customizations. Do
not restore old locks, PID files, cooldown or logrotate state. On an existing
system, handle any stale state using the operations guide, rather than blindly
deleting active locks.

### Recover the availability CSV

The private metrics repository may contain newer measurements than the backup.
Never replace a newer or divergent CSV with an older one.

If metrics synchronization is enabled, pull the private metrics repository on
Fedora. If it contains measurements, encrypt its current CSV separately,
transfer it via ADB, and decrypt it to `$restore/remote.csv` in Termux:

```bash
# Fedora (private checkout).
cd "$HOME/Projects/music-server-metrics"
transfer=$(mktemp -d "$HOME/Backups/music-server/metrics-transfer.XXXXXXXX")
git pull --ff-only &&
    age -p -o "$transfer/remote-availability.csv.age" availability.csv &&
    adb push "$transfer/remote-availability.csv.age" \
        /sdcard/Download/remote-availability.csv.age
```

```bash
# Termux, private restore directory.
age -d -o "$restore/remote.csv" /sdcard/Download/remote-availability.csv.age
```

Only continue if decryption succeeds. After recovery is verified, delete the
temporary encrypted CSV transfer on both devices.

If the private repository is configured but unreachable, postpone
synchronization and retain any available local copy until reconciliation. If
there is no remote history, use the backup and any surviving local CSV.

The following compares all available copies byte-for-byte, chooses the longest
append-only continuation, and installs it only if the other copies are its exact
prefixes. Monitoring and synchronization must still be suspended. Do not merge
divergent histories automatically.

```bash
(
    set -e
    source_csv="$HOME/.local/state/availability.csv"
    best="$restore/termux/availability.csv"
    header='check_started,first_probe,last_probe,check_finished,maintenance_start,maintenance_end,http_initial,http_final,startup_exit_code'
    check_format() {
        local actual
        IFS= read -r actual < "$1" || return 1
        [ "$actual" = "$header" ] &&
            [ "$(tail -c 1 "$1" | od -An -tu1 | tr -d '[:space:]')" = 10 ]
    }
    check_format "$best"
    for candidate in "$source_csv" "$restore/remote.csv"; do
        [ -f "$candidate" ] || continue
        check_format "$candidate"
        a=$(wc -c < "$best")
        b=$(wc -c < "$candidate")
        if (( b >= a )); then
            cmp -s -n "$a" "$best" "$candidate" || {
                echo "Divergent CSV histories; preserve both and investigate."; exit 1;
            }
            best="$candidate"
        else
            cmp -s -n "$b" "$candidate" "$best" || {
                echo "Divergent CSV histories; preserve both and investigate."; exit 1;
            }
        fi
    done
    if [ "$best" != "$source_csv" ]; then
        install -m 600 "$best" "$source_csv"
    fi
    echo "Availability history selected: $(wc -l < "$source_csv") lines"
)
```

This does not modify the remote repository. If metrics are enabled, check the
private repository is still private. On a replacement device revoke the previous
deploy key, generate a fresh dedicated key, and verify GitHub's SSH host
fingerprint. Follow the [metrics guide](metrics-sync.md) for authentication and
a first manual sync. Do not reuse a key from an untrusted or lost device.

### Resume and verify

- Confirm the music directory exists and the bind and service port match the
  configuration.
- Resume using `~/.termux/boot/start-music-server.sh --resume`. Verify the
  startup exit status and local HTTP response, then log in and check library
  contents, playback, playlists and any other important saved data.
- Run the monitor manually; confirm the CSV is appended to and both configured
  Healthchecks signals succeed. Resume paused remote checks.
- Register monitoring job 4533. For optional metrics synchronization, verify a
  manual upload/report before registering job 4534. Refer to the respective
  guides for the exact commands.
- Verify scheduled execution, and reboot/first-unlock behavior.
- Keep the encrypted archive on Fedora. Remove only known temporary decrypted
  staging files and shared-storage transfer files after successful verification.
  Do not delete the separate music copy.

The private metrics repository backs up monitoring measurements only, not the
Navidrome database. A single physical computer holding the only off-device
backup remains a single point of failure; this procedure does not claim
multi-site or disaster-proof protection.

## References

- [Navidrome backup documentation](https://www.navidrome.org/docs/usage/backup/)
  — its built-in database backup does not replace a configuration/music backup;
  restoration requires a stopped service.
- [age manual](https://github.com/FiloSottile/age/blob/main/doc/age.1.ronn) —
  interactive passphrase encryption and authenticated ciphertext.
- [Fedora age package](https://packages.fedoraproject.org/pkgs/age/age/)
