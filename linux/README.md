# Traykit: the Linux edition

Traykit brings the utilities of the macOS app [Vorssaint](https://github.com/vorssaint/vorssaint-utils)
to Linux, behind a single tray icon. It is a rewrite in Python with GTK 4 and
libadwaita, using Linux tools (PipeWire/PulseAudio, `/proc`, systemd), because the
macOS code is built on AppKit and Apple frameworks that do not exist on Linux.

> Traykit is an unofficial port based on Vorssaint's GPL source code. It is not
> affiliated with or endorsed by the Vorssaint project. As
> [TRADEMARKS.md](../TRADEMARKS.md) requires, it uses its own name, icon and
> application ID.

## Features

Install only what you use: the **Features** page turns each one on or off and has
presets (Essentials, Developer, Everything).

| Feature | What it does | Based on |
|---|---|---|
| Volume mixer | Per-app volume up to 150%, mute, send an app to another output, switch the default output, mute every microphone | `pactl` (PipeWire or PulseAudio) |
| System monitor | CPU with per-core load, memory and swap, network speed, temperatures, disks, battery, graphs of the last minute | `/proc`, `/sys` |
| Clipboard history | Last copies, pins, search; private keys and access tokens are skipped | `xclip` or `wl-clipboard` |
| Text snippets | Saved text with `{date}`, `{time}`, `{datetime}`, `{clipboard}` placeholders | |
| Keep awake | Stop screen lock, suspend, or lid-close suspend, with a timer | `systemd-inhibit` |
| Port manager | Which process listens on which port, whether it is reachable from the network, stop it | `ss` |
| Process killer | Heaviest processes by memory or CPU, quit or force quit | `/proc` |
| Cleaner | Thumbnails, trash, pip/npm/yarn/cargo/go/gradle and browser caches | |
| URL cleaner | Remove tracking parameters (`utm_*`, `fbclid`, YouTube `si`…), automatically on copy if you want | ported from Vorssaint |
| Discord music status | The music the island sees (Deezer, Spotify…) as "Listening to" on Discord, with cover, time and a link; paused clears it | Discord's local RPC |
| Modes | Work, Focus, Night…: choose what drops down from the island (everything, chosen apps, nothing) and keep the computer awake; switch them in one click in the island or the tray | |

The tray menu gives quick access to keep awake, the next audio output, microphone
mute, link cleaning, recent copies and snippets.

## Dynamic island (GNOME)

The macOS notch becomes **Traykit Island**, a GNOME Shell extension that turns
the clock in the middle of the top bar into a black pill. A click anywhere on it,
the time included, opens the island; GNOME's calendar menu no longer opens, and
its shortcut (Super+V) opens the island too.

- **Compact:** the track playing with its artwork and a live equalizer, a running
  timer, and indicators for keep awake and a muted microphone. Scroll on it to
  change the volume.
- **Alerts:** it grows for a moment to show the volume, a new track, the charger
  being plugged in or out, a microphone being muted, or a timer that ends.
- **Expanded (click):** time and battery, your notifications (open one with a
  click, dismiss it, or clear them all), the player with artwork, progress and
  controls (any MPRIS player: Spotify, Firefox, VLC, Rhythmbox…), the volume
  slider, quick toggles (keep awake, mic, next output, clean link, open Traykit),
  timers of 1 to 25 minutes, and your last three copies.

Music, volume, microphone, battery and timers work on their own. Keep awake,
output switching, link cleaning and recent copies need the Traykit app running
(`traykit tray`); the island talks to it over D-Bus.

**Messages from scripts and AI assistants.** The island takes messages on the
session bus (`io.github.luxinenglish.TraykitIsland.Notify`): it grows to show the
title, and the card keeps the message with your notifications. From a terminal:

```sh
traykit notify "Backup finished" "All files are saved." --kind done
```

`traykit mcp` is an MCP server with one `notify` tool, so an assistant can tell
you a long task is done or that it needs you. For Claude Code:

```sh
claude mcp add --scope user traykit -- traykit mcp
```

When the island is not running, messages fall back to a desktop notification.

**Discord filter.** Only the messages of the people and servers you pick, by
their IDs, with their avatar; a click opens the conversation. It uses Discord's
local RPC with your own application: create one at
discord.com/developers/applications, add a redirect such as `http://localhost/`
under OAuth2, then set it up in Traykit's Discord page or from a terminal:

```sh
traykit discord client CLIENT_ID
traykit discord redirect http://localhost/
traykit discord add-user USER_ID      # Developer Mode, right-click, Copy ID
traykit discord add-server SERVER_ID
traykit tray                          # Discord asks once to approve the app
```

While it runs, Discord's own notifications stay out of the island (`traykit
discord show-others` lets them in). The token is kept in
`~/.local/share/traykit/discord-token.json`, readable only by you.

The `.deb` and `install.sh` install the extension. On Wayland, log out and back in
once so GNOME Shell sees it, then:

```sh
gnome-extensions enable traykit-island@luxinenglish.github.io
```

The release also has a `.shell-extension.zip` for `gnome-extensions install`.
GNOME Shell 46 to 50 are supported. On other desktops, the tray icon covers the
same controls.

Not ported (they depend on macOS internals): Dock previews, window snapping, the
app switcher, Finder extensions, fan control, Homebrew, and the island's
calendar, lyrics, camera and AI-agent sections.

## Install

**Debian, Ubuntu 24.04 and later:** download `traykit_<version>_all.deb` from
[Releases](https://github.com/Luxinenglish/vorssaint-utils-linux/releases), then

```sh
sudo apt install ./traykit_*_all.deb
```

**Any distribution:** install the dependencies, then run the script from a source
checkout or the release tarball.

```sh
# Fedora:   sudo dnf install python3-gobject gtk4 libadwaita pulseaudio-utils iproute xclip
# Arch:     sudo pacman -S python-gobject gtk4 libadwaita libpulse iproute2 xclip
# Debian:   sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 pulseaudio-utils iproute2 xclip
linux/packaging/install.sh              # into ~/.local
linux/packaging/install.sh --autostart  # and start in the tray at login
linux/packaging/install.sh --uninstall
```

Requirements: Python 3.10+, GTK 4.10+, libadwaita 1.4+.

**Tray icon on GNOME:** GNOME needs the
[AppIndicator extension](https://extensions.gnome.org/extension/615/appindicator-support/)
(already on Ubuntu). KDE, XFCE, Cinnamon, MATE and Budgie show it natively.
Without a tray, closing the window quits Traykit.

## Command line

```sh
traykit                 # open the window (and the tray icon)
traykit tray            # start in the background, tray icon only
traykit monitor [--json]
traykit mixer list | set INDEX PERCENT | next-output | mic-mute
traykit ports
traykit clean-url [URL] # without URL: cleans the link on the clipboard
traykit keep-awake [--mode idle|system|lid]
traykit notify TITLE [BODY] [--kind info|done|question|warning|error]
traykit mcp             # MCP server on stdio (see the island section)
traykit discord status | client ID | redirect URI | add-user ID | add-server ID | remove ID
traykit mode list | on NAME | off | remove NAME
traykit mode add NAME [--only APP,APP | --silent] [--keep-awake] [--icon ICON]
traykit --selftest
```

`traykit mixer mic-mute` and `traykit mixer next-output` are good candidates for
keyboard shortcuts in your desktop settings.

## Privacy

No account, no telemetry, and no network access, except for the optional
Discord filter: it talks to discord.com to get and refresh its token and fetches
avatars from Discord's CDN (messages come from the local Discord app). Settings live in
`~/.config/traykit/settings.json`, the clipboard history and snippets in
`~/.local/share/traykit/`, all readable only by you (mode 0600).

## Development

```sh
cd linux
PYTHONPATH=src python3 -m traykit     # run from source
python3 -m pytest                     # unit tests, plus GUI tests on a virtual display
pipx run ruff check .
./packaging/build-deb.sh              # dist/traykit_<version>_all.deb
```

`tools/island-headless.sh OUTDIR` loads the island in a headless GNOME Shell with
its own HOME and D-Bus, plays a fake track, and saves screenshots of the pill, an
alert, a timer and the expanded card (`tests/test_island.py` runs it).

Working on the island needs no new session for each change: `extension.js` is a
small loader that imports `island.js` and `mpris.js` afresh when they change, so
`tools/island-reload.sh` copies the extension and turns it off and on. Only a
change to `extension.js` itself needs a new session.

The GUI test (`tests/test_gui.py`) opens every page and the tray menu with
`tools/headless.sh`: a virtual GTK Broadway display and a private D-Bus session,
so nothing appears on your desktop. `tools/headless.sh python3 tests/gui_smoke.py OUTDIR`
also saves a screenshot of each page.

Layout: `src/traykit/core` (settings, features, URL rules), `src/traykit/services`
(everything that talks to the system, no GTK), `src/traykit/ui` (window, pages, tray,
D-Bus interface), `gnome-extension/` (the island).

## Releasing

Update `__version__` in `src/traykit/__init__.py` and add a dated entry to
[CHANGELOG.md](CHANGELOG.md), then push a tag `vX.Y.Z` on main. The Release
workflow tests, builds the `.deb` and tarball, and publishes them with checksums.

## License

GPL-3.0-or-later, like the original project. See [LICENSE](../LICENSE).
