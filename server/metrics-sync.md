# Optional private metrics synchronization

[Server operations](README.md) · [Reliability analytics](../tools/music-server-stats/README.md)

Keep an off-device copy of the cumulative availability CSV and generate
daily reports without running Python or Matplotlib on the Android server.
This feature is optional and independent of playback, automatic recovery
and Healthchecks notifications.

## Design

- Termux JobScheduler requests one synchronization per 24 hours (job 4534).
- The synchronization script briefly acquires the monitor lock to copy
  the CSV, releases it, and uploads a snapshot using Git over SSH.
- The destination is a separate **private** GitHub repository, initialized
  with a main branch. Never use the public source repository or an exchange
  repository for real measurements.
- A push changing the CSV triggers GitHub Actions. The workflow reuses the
  existing analytics tool at a specific reviewed commit to generate text,
  JSON and four SVG charts from one rolling 24-hour dataset.
- Only the latest reports appear in the working tree; previous published
  reports and CSV versions are available through Git history.

This is a small off-device copy of the monitoring history, not a backup
of the music collection, Navidrome database, configuration, or credentials.
The CSV remains authoritative on the phone. For application data and local configuration, see [manual backup and restoration](backup-restore.md).

A scheduled period is a request, not an exact time of day. If Android
delays a job or the network is unavailable, the next successful sync
uploads all accumulated measurements. Missed daily reports are not
backfilled. If the CSV is unchanged, no commit or report run is needed.
Reports describe the last 24 hours at generation time, not necessarily
a complete calendar day; coverage is relative to the observed period.
The metadata records the actual window, last measurement and dataset hash.

## 1. Prepare a private repository (Fedora)

Create a new repository on GitHub, for example
`neri-iula/music-server-metrics`. Select **Private**, initialize it with a
README, and ensure the default branch is called `main`.

The following commands use that example name. Adapt it if necessary.

```bash
gh repo view neri-iula/music-server-metrics --json visibility,defaultBranchRef
```

Confirm PRIVATE and main before proceeding.

```bash
cd ~/Projects
gh repo clone neri-iula/music-server-metrics
cd music-server-metrics

mkdir -p .github/workflows
cp ~/Projects/music-server/server/metrics-repository/README.md README.md
cp ~/Projects/music-server/server/metrics-repository/.github/workflows/daily-report.yml \
    .github/workflows/daily-report.yml

git add README.md .github/workflows/daily-report.yml
git diff --cached --check
git commit -m "Configure private metrics reporting"
git push
```

Allow GitHub Actions in this private repository. The workflow requests
`contents: write` for its own repository so it can commit generated
reports. It checks out public analytics code at a pinned revision, with
credential persistence disabled for that checkout. Do not copy secrets
into the metrics repository or give its workflow broader permissions.
The main branch must permit the deploy key and workflow to push.

GitHub Actions uses the account's private-repository compute allowance.
One short Linux workflow per successful daily sync should be modest, but
check usage and configure a spending limit if appropriate. There is no
need for a self-hosted runner or an additional notification service.

## 2. Create the dedicated deploy key (A12, Termux)

```bash
pkg install git openssh
install -d -m 700 "$HOME/.ssh" "$HOME/.config/music-server"

if [ ! -e "$HOME/.ssh/music-server-metrics" ] &&
   [ ! -e "$HOME/.ssh/music-server-metrics.pub" ]; then
    ssh-keygen -t ed25519 -N '' -C "music-server-metrics" \
        -f "$HOME/.ssh/music-server-metrics"
fi

chmod 600 "$HOME/.ssh/music-server-metrics"
cat "$HOME/.ssh/music-server-metrics.pub"
```

In the **private metrics repository**, go to Settings → Deploy keys →
Add deploy key. Paste only the public key (the `.pub` file), give it a
recognizable title, and enable **Allow write access**.

This dedicated key is intentionally unencrypted so an unattended job
can use it. It is not your GitHub account key and must not be added as
an account-level SSH key. Anyone obtaining the private key can read and
write the private metrics repository until the deploy key is revoked.
Keep it in Termux private storage, never in the exchange repository,
shared storage, chat, logs, or unprotected backups.

Verify the SSH host on the first connection. If SSH asks whether to trust
the key, compare its fingerprint with
[GitHub's published SSH key fingerprints](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints)
before accepting. Stop if it does not match.

```bash
ssh -F /dev/null \
    -i "$HOME/.ssh/music-server-metrics" \
    -o IdentitiesOnly=yes -o IdentityAgent=none \
    -o StrictHostKeyChecking=ask -T git@github.com
```

A successful GitHub authentication message followed by “GitHub does not
provide shell access” is expected; this test normally exits with status 1.

## 3. Configure and install the sync script

In Termux, set the exact verified private repository:

```bash
(umask 077; printf '%s\n' 'neri-iula/music-server-metrics' \
    > "$HOME/.config/music-server/metrics-repository")
chmod 600 "$HOME/.config/music-server/metrics-repository"
```

The file contains only the destination repository name. It is separate
from the SSH key and is not a shell script. Check the repository visibility
yourself: Git over SSH does not establish that a remote is private.

From Fedora, with the reviewed files in the local music-server checkout
and the A12 authorized over ADB:

```bash
cd ~/Projects/music-server
sha256sum server/scripts/sync-metrics.sh
adb push server/scripts/sync-metrics.sh /sdcard/Download/sync-metrics.sh
```

In Termux, compare the checksum to the Fedora output before installing:

```bash
sha256sum /sdcard/Download/sync-metrics.sh
bash -n /sdcard/Download/sync-metrics.sh
```

Only if both checks succeed:

```bash
install -d -m 700 "$HOME/bin"
install -m 700 /sdcard/Download/sync-metrics.sh "$HOME/bin/sync-metrics.sh"
```

This does not replace the monitor or any startup/shutdown script.
Do not cancel monitoring or stop Navidrome for this installation.

## 4. Verify a manual sync

In Termux:

```bash
"$HOME/bin/sync-metrics.sh"
echo "Sync exit status: $?"
tail -n 25 "$HOME/.local/state/music-server-metrics-sync.last.log"
```

Exit 0 means the upload succeeded or the remote CSV was already current.
The log contains only the latest synchronization attempt; it never
contains the private key. Exit 75 means an overlapping run was skipped.
Other nonzero exits indicate an error; review the log.

On Fedora:

```bash
gh run list --repo neri-iula/music-server-metrics --limit 5
```

Open the matching run in GitHub or watch it by its run ID. Confirm it
succeeds before scheduling. Once it finishes:

```bash
cd ~/Projects/music-server-metrics
git pull --ff-only
ls -lh availability.csv reports/latest/
cat reports/latest/metadata.json
cat reports/latest/report.txt
```

Confirm that the CSV contains your measurements and all four charts
exist. On a second manual sync with no new measurements, expect an
“already current” message and no new upload commit. If the first workflow
fails after uploading the CSV, fix the workflow and rerun it in Actions.

## 5. Schedule daily synchronization

Only after a successful manual upload and report generation, check
existing jobs on the phone:

```bash
termux-job-scheduler --pending
```

Confirm ID 4534 is unused. Then schedule it:

```bash
termux-job-scheduler \
    --script "$HOME/bin/sync-metrics.sh" \
    --job-id 4534 \
    --period-ms 86400000 \
    --persisted true

termux-job-scheduler --pending
```

Job 4533 continues the normal 15-minute monitoring. The sync has a
separate lock, and the monitor lock is held only while copying the CSV.
Network calls are time-bounded; no playback, recovery or Healthchecks
behavior is changed. Scheduling can be deferred by Android, including
battery restrictions and reboot/unlock conditions.

## Operations

- Browse the latest reports in the private repository or pull the
  private repository on Fedora.
- Run a full-history analysis manually using the downloaded CSV directly:

  ```bash
  python3 ~/Projects/music-server/tools/music-server-stats/stats.py \
      ~/Projects/music-server-metrics/availability.csv
  ```

- If a sync fails, the original CSV remains untouched. Re-run the sync
  manually or wait for the next scheduled attempt. A later successful
  push includes all locally accumulated rows.
- If the remote history is longer than or differs from the local CSV,
  the script deliberately refuses to overwrite it. Preserve both files
  and reconcile them before resuming.
- Never edit the synchronized CSV in GitHub. Avoid force-pushing,
  rewriting history or resetting the authoritative phone CSV.
- If the workflow says the branch advanced, the report was not allowed
  to overwrite a newer revision. A newer CSV push triggers a fresh run;
  alternatively rerun the workflow manually against the current main
  branch after the latest CSV arrives.
- If reports are stale despite successful syncs, check Actions and the
  metadata timestamp. Successful uploads do not guarantee successful
  report generation.
- Historical reports can be retrieved from older Git commits. Git
  history retains generated outputs, so repository size will grow over
  time. Reconsider retention if it becomes significant.

To **disable synchronization only**, cancel job 4534 (do not cancel
4533):

```bash
termux-job-scheduler --cancel --job-id 4534
```

If retiring this feature or losing control of the key, revoke the deploy
key in GitHub. Do not make the metrics repository public even if the
latest CSV has been deleted: its history may still contain observations.

## Verification

Run the offline regression tests on Fedora from the public repository:

```bash
python3 -m unittest discover -s server/tests -v
```

Tests use isolated Git repositories without actual credentials. The
reference Android deployment has also verified SSH authentication with
the dedicated deploy key, a manual upload, an autonomously scheduled
upload and the hosted Actions workflow. The generated report metadata
identified the synchronized dataset revision. Persisted registration of
both jobs was confirmed; autonomous synchronization after a subsequent
reboot has not been separately validated. Repeat the deployment checks
on your own device and after relevant changes.
