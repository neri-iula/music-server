# Initial server setup

[Project overview](../README.md) · [Server operations](../server/README.md)

The following instructions describe the initial setup using the tested Debian 13 / ARM64 environment. Paths and device-specific values may need to be adapted. Commands marked **Termux** run in the Android terminal; commands marked **Debian** run inside the PRoot container. These instructions describe the reference setup; a fresh installation on another device has not been validated. If you already have a working Navidrome deployment, do not reinstall it merely to add these scripts.

## 1. Install Termux

Install Termux from a trusted distribution source, such as F-Droid, and obtain its companion apps from compatible distribution sources. Open Termux, then grant storage access when prompted:

```bash
termux-setup-storage
```

Check that Termux can access the microSD card under `/storage/`. Android storage permissions apply even inside PRoot.

## 2. Install PRoot-Distro and Debian

Inside Termux (use the image-based syntax for the reference PRoot-Distro version):

```bash
pkg update && pkg upgrade
pkg install proot-distro
proot-distro install --name debian debian:13
```

The command uses a Debian 13 image tag and the container name `debian`, which is required by the deployment scripts. See the [PRoot-Distro documentation](https://github.com/termux/proot-distro) for the image-based installation syntax. Skip installation if you already have the intended container.

Log into Debian:

```bash
proot-distro login debian
```

Verify the architecture and distribution, then update the Debian packages:

```bash
uname -m
cat /etc/os-release
apt update && apt upgrade
```

The tested environment reports `aarch64` and Debian 13 (Trixie).

## 3. Install FFmpeg

Inside Debian:

```bash
apt install ffmpeg nano ca-certificates
```

## 4. Install Navidrome

Inside Debian, download the Linux ARM64 Debian package for the tested release, [Navidrome v0.64.2](https://github.com/navidrome/navidrome/releases/tag/v0.64.2), into a temporary working directory and name it `navidrome.deb`. Calculate its SHA-256 checksum:

```bash
sha256sum navidrome.deb
```

Compare it with the checksum published for the corresponding official release asset before proceeding. The tested installation extracted the executable rather than installing a system service:

```bash
dpkg-deb -x navidrome.deb extracted
install -m 755 extracted/usr/bin/navidrome /usr/local/bin/navidrome
navidrome --version
```

The deployment scripts expect the executable at `/usr/local/bin/navidrome`. Review upstream release notes and security updates before choosing a version; validate any different version with the operational scripts.

## 5. Make the microSD music library accessible

Find the microSD card's actual Android storage path. It commonly resembles:

```text
/storage/YOUR-SDCARD-ID
```

The identifier is device-specific. Replace `YOUR-SDCARD-ID` with the actual directory name in every relevant command or configuration file.

While still inside Debian, create the bind destination and return to Termux:

```bash
mkdir -p /media/microsd
exit
```

In Termux, check that the music directory exists and log into Debian with the card bound into the Linux environment:

```bash
ls -ld /storage/YOUR-SDCARD-ID/Music
proot-distro login debian --bind /storage/YOUR-SDCARD-ID:/media/microsd
```

Inside this Debian session, verify the mounted library:

```bash
ls -ld /media/microsd/Music
```

The original music files remain on the microSD card. The bind option is required whenever a new PRoot session needs to access this path.

## 6. Configure Navidrome

Inside Debian, create the configuration directory and file:

```bash
mkdir -p /etc/navidrome
nano /etc/navidrome/navidrome.toml
```

Example configuration (also provided in [config/navidrome.example.toml](../config/navidrome.example.toml)):

```toml
MusicFolder = "/media/microsd/Music"
DataFolder = "/var/lib/navidrome"

Address = "0.0.0.0"
Port = 4533

Scanner.Schedule = "@every 1h"
LogLevel = "info"
```

Create the data directory:

```bash
mkdir -p /var/lib/navidrome
```

Start Navidrome in the foreground for the initial test:

```bash
navidrome --configfile /etc/navidrome/navidrome.toml
```

Open the web interface on the server phone:

```text
http://127.0.0.1:4533
```

Create the administrator account through the web interface, then test playback. Keep this foreground instance running while configuring and testing remote playback in the next two steps.

## 7. Configure remote access with Tailscale

Install Tailscale on both Android phones and sign in to the same tailnet.

Enable Tailscale on the server phone and note its Tailscale IP address. Restrict access to the intended tailnet devices. On the reference server, Android's Always-on VPN setting and unrestricted battery usage allow Tailscale to reconnect after reboot and first unlock.

The client can connect to:

```text
http://SERVER-TAILSCALE-IP:4533
```

Replace `SERVER-TAILSCALE-IP` with the server phone's actual Tailscale IP address.

No router port forwarding is required.

The Tailscale tunnel encrypts traffic between devices. Direct HTTP access on the local network is not independently encrypted. Navidrome listens on all available IPv4 interfaces with the example configuration; do not forward its port publicly. Use a trusted local network or the tailnet.

## 8. Install and configure Subtracks

Install Subtracks on the client Android phone.

Add the Navidrome server using the server's address and port:

```text
http://SERVER-TAILSCALE-IP:4533
```

Enter the Navidrome account credentials. Use a separate non-administrator account for everyday listening, if possible.

Subtracks communicates with Navidrome through the Subsonic API. Verify streaming from the client using the Tailscale address. Once this initial test succeeds, return to the Debian terminal, stop the foreground Navidrome instance with Ctrl+C, and run `exit` to return to Termux. Do not start a second instance while the initial one is still running.

## 9. Prepare for managed operation

Install the Termux:Boot and Termux:API Android companion apps from a compatible distribution source, open them at least once, and allow their required permissions. Then install the command-line packages in Termux:

```bash
pkg install coreutils curl procps util-linux logrotate termux-api nano
termux-battery-status
```

The battery command is a quick check that the Termux:API companion integration works. On the server, allow unrestricted battery usage for the relevant apps where available. Android may still restrict background processes and require the first unlock after a reboot.

Continue with the [server deployment guide](../server/README.md) to install and configure the operational scripts, schedule monitoring, and verify reboot behavior. Do not copy backup scripts into the Termux:Boot directory.

## Upstream references

- [Navidrome documentation](https://www.navidrome.org/docs/)
- [Navidrome releases](https://github.com/navidrome/navidrome/releases)
- [Termux documentation](https://termux.dev/en/)
- [PRoot-Distro documentation](https://github.com/termux/proot-distro)
- [Termux:Boot](https://f-droid.org/packages/com.termux.boot/)
- [Termux:API](https://f-droid.org/packages/com.termux.api/)
- [Tailscale documentation](https://tailscale.com/kb/)
- [Subtracks](https://github.com/austinried/subtracks)
