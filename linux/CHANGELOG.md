# Traykit changelog

All notable changes to the Linux edition. Versions follow [Semantic Versioning](https://semver.org).
A release is cut by pushing a tag `vX.Y.Z` whose version matches `traykit.__version__`
and has a dated entry below.

## [Unreleased]

### Added
- The island takes in GNOME's clock: one centred pill, and a click anywhere on it opens the island.
- Notifications in the island's card: open, dismiss or clear them.
- `traykit notify` and an MCP server (`traykit mcp`) to post messages to the island over D-Bus.
- `tools/island-reload.sh`: run a changed island without logging out.
- App notifications drop down in the island's bubble; GNOME's banners stay off while it runs.
- Discord filter: messages from chosen people and servers (by ID) reach the island, through Discord's local RPC.
- Discord music status: the track the island sees shows as "Listening to" on Discord (cover, time, link).
- Modes: made in Traykit (window, tray or `traykit mode`), switched from buttons in the island; each decides what
  drops down and can keep the computer awake.
- The island's motion: the bubble and the card grow out of the pill and fold back into it.
- Claude's 5-hour usage next to the battery in the island, from Claude Code's status line.

### Changed
- The island needs GNOME Shell 46 or later.

## [0.1.0] - 2026-12-06

### Added
- First Linux edition, rewritten in Python with GTK 4 and libadwaita.
- Tray icon over StatusNotifierItem, with keep awake, audio output switching,
  microphone mute, link cleaning, recent copies and snippets in its menu.
- Volume mixer: per-app volume with boost, mute, and routing to another output (PipeWire or PulseAudio).
- System monitor: CPU with per-core load, memory, network, temperatures, disks and battery.
- Clipboard history with pins, search and secret filtering; text snippets with placeholders.
- Keep awake on systemd inhibitor locks, with a timer.
- Port manager, process killer, cache and trash cleaner, URL tracker remover.
- Features hub with presets, settings export and import.
- `traykit` command line for shortcuts and scripts, `.deb` and tarball packages.
- Traykit Island, a GNOME Shell extension ported from the macOS notch: now playing with
  artwork, equalizer and controls, volume, microphone and charger alerts, timers, keep
  awake and recent copies. Traykit exposes a D-Bus interface for it.
