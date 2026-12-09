# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line entry point.

`traykit` with no arguments opens the window and the tray icon. Subcommands
make each feature usable from a terminal or a desktop keyboard shortcut.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from traykit import APP_NAME, __version__


def _print_monitor(as_json: bool) -> int:
    import time

    from traykit.services import sysmon
    mon = sysmon.Monitor()
    time.sleep(0.5)
    s = mon.sample()
    if as_json:
        print(json.dumps({
            "cpu": s.cpu.get("cpu", 0.0), "load": s.load,
            "memory": {"total": s.memory.total, "used": s.memory.used},
            "temperatures": [t.__dict__ for t in s.temperatures],
            "disks": [{"mount": d.mountpoint, "total": d.total, "used": d.used} for d in s.disks],
            "batteries": [b.__dict__ for b in s.batteries],
        }, indent=2))
        return 0
    hb = sysmon.human_bytes
    print(f"CPU     {s.cpu.get('cpu', 0):5.1f}%   load {s.load[0]:.2f} {s.load[1]:.2f} {s.load[2]:.2f}")
    print(f"Memory  {s.memory.percent:5.1f}%   {hb(s.memory.used)} of {hb(s.memory.total)}")
    for t in s.temperatures[:8]:
        print(f"Temp    {t.celsius:5.1f}°C  {t.chip} {t.label}")
    for d in s.disks:
        print(f"Disk    {d.percent:5.1f}%   {hb(d.used)} of {hb(d.total)}  {d.mountpoint}")
    for b in s.batteries:
        print(f"Battery {b.percent:5.1f}%   {b.status}")
    return 0


def _mixer(args) -> int:
    from traykit.services.mixer import Mixer
    m = Mixer()
    if args.action == "list":
        for d in m.outputs():
            print(f"{'*' if d.is_default else ' '} output {d.volume:3d}% {d.description}")
        for s in m.streams():
            print(f"  [{s.index}] {s.volume:3d}%{' muted' if s.muted else ''} {s.app} {s.title}")
    elif args.action == "set":
        m.set_stream_volume(args.index, args.percent)
    elif args.action == "next-output":
        print(m.cycle_output() or "Only one output")
    elif args.action == "mic-mute":
        print("Microphones muted" if m.toggle_mic_mute() else "Microphones live")
    return 0


def _ports(_args) -> int:
    from traykit.services import ports
    for p in ports.listeners():
        print(f"{p.protocol:4} {p.port:6} {p.address:20} {p.process or '?'} {p.pid or ''}")
    return 0


def _clean_url(args) -> int:
    from traykit.core import urlclean
    from traykit.core.settings import Settings
    s = Settings()
    rules = urlclean.rules_from(s.get("urlcleaner.global"), s.get("urlcleaner.sites"),
                                s.get("urlcleaner.disabled"))
    text = args.url
    if text is None:
        from traykit.services import clipboard
        text = clipboard.read_text() or ""
    result = urlclean.clean(text, rules)
    if result is None:
        print("Not a link", file=sys.stderr)
        return 1
    if args.url is None and result.removed:
        from traykit.services import clipboard
        clipboard.write_text(result.url)
    print(result.url)
    return 0


def selftest() -> int:
    """Exercise every non-graphical part; used by CI and packaging."""
    from traykit.core import features, urlclean
    from traykit.services import cleaner, processes, sysmon
    failures = []

    def check(name, cond):
        print(f"{'ok  ' if cond else 'FAIL'} {name}")
        if not cond:
            failures.append(name)

    check("feature catalog", len(features.CATALOG) >= 9 and all(
        set(v) <= set(features.BY_KEY) for v in features.PRESETS.values()))
    check("url cleaner", urlclean.clean("https://a.com/?utm_source=x&q=1").url == "https://a.com/?q=1")
    snap = sysmon.Monitor().sample()
    check("system monitor", snap.memory.total > 0 and "cpu" in snap.cpu)
    check("process list", any(p.pid == os.getpid() for p in processes.list_processes()))
    check("cleaner scan", isinstance(cleaner.scan(), list))
    try:
        import gi  # noqa: F401
        check("PyGObject present", True)
    except ImportError:
        print("skip PyGObject not installed (graphical interface unavailable)")
    print("selftest", "failed" if failures else "passed")
    return 1 if failures else 0


def _reload_running_app() -> bool:
    try:
        from gi.repository import Gio
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("io.github.luxinenglish.Traykit", "/io/github/luxinenglish/Traykit",
                      "io.github.luxinenglish.Traykit.Island", "ReloadSettings", None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 3000, None)
        return True
    except Exception:  # noqa: BLE001 - not running, or no D-Bus: the next start reads the file
        return False


def _call_running_app(method: str, signature: str = "", *values) -> bool:
    """Call Traykit's D-Bus interface; False when it is not running."""
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("io.github.luxinenglish.Traykit", "/io/github/luxinenglish/Traykit",
                      "io.github.luxinenglish.Traykit.Island", method,
                      GLib.Variant(f"({signature})", values) if signature else None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 3000, None)
        return True
    except Exception:  # noqa: BLE001 - not running, or no D-Bus
        return False


def _mode(args, parser) -> int:
    from traykit.core import modes
    from traykit.core.settings import Settings
    s = Settings()
    name = " ".join(args.name or []).strip()
    if args.action == "list":
        current = modes.active(s)
        for m in modes.all_modes(s):
            rule = {"all": "everything", "none": "nothing",
                    "allowed": "only " + (", ".join(m["apps"]) or "(no app yet)")}[m["notifications"]]
            mark = "*" if current and current["id"] == m["id"] else " "
            print(f"{mark} {m['name']}: {rule}{', keeps awake' if m['keep_awake'] else ''}")
        if not modes.all_modes(s):
            print("no mode yet: traykit mode add NAME")
        return 0
    if args.action == "off":
        if not _call_running_app("SetMode", "s", ""):
            s.set("modes.active", "")
        print("no mode on")
        return 0
    if not name:
        parser.error(f"mode {args.action} needs a NAME")
    mode = modes.find(s, name)
    if args.action == "on":
        if not mode:
            parser.error(f"no mode called {name!r} (see: traykit mode list)")
        if not _call_running_app("SetMode", "s", mode["id"]):
            s.set("modes.active", mode["id"])
        print(f"{mode['name']} is on")
        return 0
    if args.action == "remove":
        if not mode:
            parser.error(f"no mode called {name!r}")
        modes.remove(s, mode["id"])
    elif args.action == "add":
        mode = mode or modes.new(name)
        if args.icon:
            mode["icon"] = args.icon
        if args.only is not None:
            mode["notifications"] = modes.NOTIFY_ALLOWED
            mode["apps"] = [a for a in args.only.split(",") if a.strip()]
        if args.silent:
            mode["notifications"] = modes.NOTIFY_NONE
        if args.keep_awake is not None:
            mode["keep_awake"] = args.keep_awake
        modes.save(s, mode)
    print("saved" + (" (Traykit reloaded)" if _reload_running_app() else ""))
    return 0


def _discord(args, parser) -> int:
    from traykit.core.settings import Settings
    from traykit.services import discord
    s = Settings()
    action, value = args.action, (args.value or "").strip()
    needs_id = action in ("client", "add-user", "add-server", "remove")
    if needs_id and not discord.valid_id(value):
        parser.error(f"discord {action} needs an ID (a long number)")
    if action == "status":
        print(f"feature installed: {'yes' if s.is_installed('discord') else 'no'}")
        print(f"client ID: {s.get('discord.client_id') or '(not set)'}")
        print(f"redirect URI: {s.get('discord.redirect_uri') or '(none)'}")
        print(f"authorized: {'yes' if discord.token_path().exists() else 'not yet'}")
        print(f"other Discord notifications: {'shown' if s.get('discord.show_others') else 'hidden'}")
        print(f"sound: {'on' if s.get('discord.sound') else 'off'}")
        print("people:", ", ".join(s.get("discord.users") or []) or "(none)")
        print("servers:", ", ".join(s.get("discord.guilds") or []) or "(none)")
        return 0
    if action == "client":
        if value != s.get("discord.client_id"):
            discord.forget_token()
        s.set("discord.client_id", value)
        s.install("discord")
    elif action == "redirect":
        s.set("discord.redirect_uri", value)
    elif action in ("add-user", "add-server"):
        key = "discord.users" if action == "add-user" else "discord.guilds"
        ids = list(s.get(key) or [])
        if value not in ids:
            s.set(key, ids + [value])
    elif action == "remove":
        for key in ("discord.users", "discord.guilds"):
            s.set(key, [i for i in s.get(key) or [] if i != value])
    elif action in ("show-others", "hide-others"):
        s.set("discord.show_others", action == "show-others")
    elif action in ("sound-on", "sound-off"):
        s.set("discord.sound", action == "sound-on")
    elif action == "forget":
        discord.forget_token()
    print("saved" + (" (Traykit reloaded)" if _reload_running_app() else
                     " (start Traykit, `traykit tray`, to use it)"))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="traykit", description=f"{APP_NAME} Linux utilities")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--selftest", action="store_true", help="run built-in checks and exit")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("window", help="open the main window")
    sub.add_parser("tray", help="start in the background with only the tray icon")
    mon = sub.add_parser("monitor", help="print system metrics")
    mon.add_argument("--json", action="store_true")
    mix = sub.add_parser("mixer", help="per-app volume")
    mix.add_argument("action", choices=["list", "set", "next-output", "mic-mute"])
    mix.add_argument("index", type=int, nargs="?")
    mix.add_argument("percent", type=int, nargs="?")
    sub.add_parser("ports", help="list listening ports")
    ka = sub.add_parser("keep-awake", help="block sleep until interrupted")
    ka.add_argument("--mode", default="idle", choices=["idle", "system", "lid"])
    cu = sub.add_parser("clean-url", help="strip trackers from a link (default: the clipboard)")
    cu.add_argument("url", nargs="?")
    no = sub.add_parser("notify", help="show a message in the GNOME island (or as a notification)")
    no.add_argument("title")
    no.add_argument("body", nargs="?", default="")
    no.add_argument("--kind", default="info", choices=["info", "done", "question", "warning", "error"])
    no.add_argument("--app", default="Traykit", help="who the message is from (default: Traykit)")
    sub.add_parser("mcp", help="MCP server on stdio, so an AI assistant can post to the island")
    dc = sub.add_parser("discord", help="Discord filter: people and servers whose messages reach the island")
    dc.add_argument("action", choices=["status", "client", "redirect", "add-user", "add-server", "remove",
                                       "show-others", "hide-others", "sound-on", "sound-off", "forget"])
    dc.add_argument("value", nargs="?")
    mo = sub.add_parser("mode", help="modes: what reaches the island, switched from the island")
    mo.add_argument("action", choices=["list", "on", "off", "add", "remove"])
    mo.add_argument("name", nargs="*", help="the mode's name")
    mo.add_argument("--only", metavar="APPS", help="add: only these apps drop down (comma separated)")
    mo.add_argument("--silent", action="store_true", help="add: nothing drops down")
    mo.add_argument("--icon", help="add: an icon name")
    mo.add_argument("--keep-awake", action=argparse.BooleanOptionalAction, default=None,
                    help="add: keep the computer awake while the mode is on")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.command == "monitor":
        return _print_monitor(args.json)
    if args.command == "mixer":
        if args.action == "set" and (args.index is None or args.percent is None):
            parser.error("mixer set needs INDEX and PERCENT")
        return _mixer(args)
    if args.command == "ports":
        return _ports(args)
    if args.command == "clean-url":
        return _clean_url(args)
    if args.command == "notify":
        from traykit.services import island
        try:
            island.send(args.title, args.body, args.kind, args.app)
        except island.NotifyError as exc:
            print(f"traykit: {exc}", file=sys.stderr)
            return 1
        return 0
    if args.command == "mcp":
        from traykit import mcp
        return mcp.serve()
    if args.command == "discord":
        return _discord(args, parser)
    if args.command == "mode":
        return _mode(args, parser)
    if args.command == "keep-awake":
        import os as _os
        _os.execvp("systemd-inhibit", ["systemd-inhibit", "--what=idle:sleep" if args.mode != "idle"
                                       else "--what=idle", "--who=Traykit", "--why=Keep awake",
                                       "sleep", "infinity"])
    try:
        from traykit.ui.app import run_app
    except (ImportError, ValueError) as exc:
        print(f"traykit: the graphical interface needs GTK 4, libadwaita and PyGObject ({exc})",
              file=sys.stderr)
        return 2
    return run_app(show_window=args.command != "tray")
