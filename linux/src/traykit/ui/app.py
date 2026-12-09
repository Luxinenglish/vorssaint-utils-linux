# SPDX-License-Identifier: GPL-3.0-or-later
"""The GTK 4 application: one window with a page per installed feature, a tray
icon, and the background services (clipboard watcher, keep awake).

The application is single-instance. Running `traykit` again raises the window
of the instance already running; `traykit tray` starts in the background.
Closing the window keeps the tray icon; "Quit" in the tray menu ends both.
"""

from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from pathlib import Path  # noqa: E402

from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from traykit import APP_ID, APP_NAME, __version__  # noqa: E402
from traykit.core import features, urlclean  # noqa: E402
from traykit.services import clipboard  # noqa: E402
from traykit.services.runner import CommandError  # noqa: E402
from traykit.ui import sni  # noqa: E402
from traykit.ui.context import Context  # noqa: E402
from traykit.ui.dbus_service import IslandService  # noqa: E402
from traykit.ui.pages import PAGES, FeaturesPage  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
TRAY_ICON = "traykit-symbolic"
TRAY_ICON_AWAKE = "weather-clear-symbolic"


class Window(Adw.ApplicationWindow):
    def __init__(self, app: TraykitApp):
        super().__init__(application=app, title=APP_NAME, default_width=920, default_height=680)
        self.app = app
        self.ctx = app.ctx
        self.pages: dict[str, Gtk.Widget] = {}
        self._timer = 0

        self.toasts = Adw.ToastOverlay()
        self.ctx.toast = lambda text: self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text),
                                                                      timeout=3))
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.sidebar = Gtk.ListBox(css_classes=["navigation-sidebar"])
        self.sidebar.connect("row-selected", self._on_select)

        side_view = Adw.ToolbarView()
        side_header = Adw.HeaderBar()
        menu = Gio.Menu()
        menu.append("About Traykit", "app.about")
        menu.append("Quit", "app.quit")
        side_header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu))
        side_view.add_top_bar(side_header)
        side_view.set_content(Gtk.ScrolledWindow(child=self.sidebar, vexpand=True))

        self.content_header = Adw.HeaderBar()
        self.content_title = Adw.WindowTitle(title=APP_NAME)
        self.content_header.set_title_widget(self.content_title)
        content_view = Adw.ToolbarView()
        content_view.add_top_bar(self.content_header)
        content_view.set_content(self.toasts)
        self.toasts.set_child(self.stack)

        self.split = Adw.NavigationSplitView(
            sidebar=Adw.NavigationPage(child=side_view, title=APP_NAME),
            content=Adw.NavigationPage(child=content_view, title=APP_NAME),
        )
        self.split.set_min_sidebar_width(220)
        self.set_content(self.split)

        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 640sp"))
        bp.add_setter(self.split, "collapsed", True)
        self.add_breakpoint(bp)

        self.ctx.listeners.append(self._on_change)
        self.rebuild()
        self.connect("close-request", self._on_close)

    # Sidebar -----------------------------------------------------------
    def _row(self, key: str, title: str, icon: str) -> Gtk.ListBoxRow:
        box = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=6, margin_end=6)
        box.append(Gtk.Image(icon_name=icon))
        box.append(Gtk.Label(label=title, xalign=0))
        row = Gtk.ListBoxRow(child=box)
        row.key = key
        return row

    def rebuild(self) -> None:
        current = getattr(self.sidebar.get_selected_row(), "key", None)
        while (row := self.sidebar.get_row_at_index(0)) is not None:
            self.sidebar.remove(row)
        installed = self.ctx.settings.data["installed"]
        for key in list(self.pages):
            if key != "features" and key not in installed:
                self.stack.remove(self.pages.pop(key))
        for key in installed:
            f = features.BY_KEY[key]
            if key not in self.pages:
                page = PAGES[key](self.ctx)
                self.pages[key] = page
                self.stack.add_named(page, key)
            self.sidebar.append(self._row(key, f.title, f.icon))
        if "features" not in self.pages:
            self.pages["features"] = FeaturesPage(self.ctx)
            self.stack.add_named(self.pages["features"], "features")
        self.sidebar.append(self._row("features", "Features", "view-grid-symbolic"))
        self.select(current if current in self.pages else (installed[0] if installed else "features"))

    def select(self, key: str) -> None:
        i = 0
        while (row := self.sidebar.get_row_at_index(i)) is not None:
            if row.key == key:
                self.sidebar.select_row(row)
                return
            i += 1

    def _on_select(self, _box, row) -> None:
        if row is None:
            return
        page = self.pages[row.key]
        self.stack.set_visible_child(page)
        self.content_title.set_title(page.title)
        self.split.set_show_content(True)
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self._safe_refresh(page)
        if page.interval:
            self._timer = GLib.timeout_add(int(page.interval * 1000), self._tick, page)

    def _tick(self, page) -> bool:
        if not self.get_visible() or self.stack.get_visible_child() is not page:
            self._timer = 0
            return False
        self._safe_refresh(page)
        return True

    def _safe_refresh(self, page) -> None:
        try:
            page.refresh()
        except (CommandError, OSError) as exc:
            self.ctx.toast(str(exc))

    def _on_change(self, what: str) -> None:
        if what == "features":
            self.rebuild()

    def _on_close(self, *_):
        if self.app.tray and self.app.tray.registered:
            self.set_visible(False)
            return True  # keep running in the tray
        return False

    def present_page(self, key: str | None = None) -> None:
        if key:
            self.select(key)
        self.present()
        row = self.sidebar.get_selected_row()
        if row is not None:
            self._on_select(self.sidebar, row)


class TraykitApp(Adw.Application):
    def __init__(self, show_window: bool = True):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.show_window = show_window
        self.ctx: Context | None = None
        self.window: Window | None = None
        self.tray: sni.TrayIcon | None = None
        self.watcher: clipboard.PollingWatcher | None = None
        self.island: IslandService | None = None

    # Lifecycle ---------------------------------------------------------
    def do_startup(self):
        Adw.Application.do_startup(self)
        display = Gdk.Display.get_default()
        if display is not None:  # icons work before installation too
            Gtk.IconTheme.get_for_display(display).add_search_path(str(DATA_DIR))
        self.ctx = Context()
        self.ctx.listeners.append(self._on_change)
        for name, cb in (("about", self._about), ("quit", lambda *_: self.quit())):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", cb)
            self.add_action(action)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.hold()  # stay alive in the tray when the window closes
        try:
            self.tray = sni.TrayIcon(APP_ID, APP_NAME, TRAY_ICON, self.open_window, str(DATA_DIR))
            self.tray.start()
        except GLib.Error as exc:
            print(f"traykit: no tray icon: {exc.message}", file=sys.stderr)
            self.tray = None
        self._update_tray()
        self._sync_watcher()
        self._sync_discord()
        self._sync_presence()
        connection = self.get_dbus_connection()
        if connection is not None:
            self.island = IslandService(self)
            self.island.register(connection)
        GLib.timeout_add_seconds(30, self._periodic)

    def do_command_line(self, command_line):
        args = command_line.get_arguments()[1:]
        if "--background" in args and self.window is None:
            return 0
        self.open_window()
        return 0

    def do_shutdown(self):
        if self.island:
            self.island.unregister()
        if self.ctx:
            self.ctx.keepawake.stop()
        if self.watcher:
            self.watcher.stop()
        if self.ctx and self.ctx.discord:
            self.ctx.discord.stop()
        if self.ctx and self.ctx.presence:
            self.ctx.presence.stop()  # clears the status on Discord
        if self.tray:
            self.tray.stop()
        Adw.Application.do_shutdown(self)

    def open_window(self, page: str | None = None) -> None:
        if self.window is None:
            self.window = Window(self)
        self.window.present_page(page)

    # Background services ---------------------------------------------
    def _sync_watcher(self) -> None:
        want = self.ctx.settings.is_installed("clipboard") or self.ctx.settings.get("clipboard.clean_urls")
        if want and self.watcher is None and clipboard.backend():
            self.watcher = clipboard.PollingWatcher(lambda text: GLib.idle_add(self._on_copy, text))
            self.watcher.start()
        elif not want and self.watcher is not None:
            self.watcher.stop()
            self.watcher = None

    def _sync_discord(self) -> None:
        """Run the Discord connector while the feature is installed and has a client ID."""
        from traykit.services import discord
        s = self.ctx.settings
        want = s.is_installed("discord") and discord.valid_id(str(s.get("discord.client_id") or ""))
        if self.ctx.discord is None:
            self.ctx.discord = discord.Connector(
                s, lambda m, icon: GLib.idle_add(self._on_discord, m, icon),
                lambda state: GLib.idle_add(self.ctx.notify, "discord"))
        if want and not self.ctx.discord.running:
            self.ctx.discord.start()
        elif not want and self.ctx.discord.running:
            self.ctx.discord.stop()

    def _sync_presence(self) -> None:
        """Run the music status while its feature is on and a Discord application is set."""
        from traykit.services import discord, presence
        s = self.ctx.settings
        client = str(s.get("discord.client_id") or "")
        players = [str(p) for p in s.get("presence.players") or []]
        want = s.is_installed("presence") and discord.valid_id(client)
        p = self.ctx.presence
        if p and (not want or p.client_id != client or p.players != players):
            p.stop()
            self.ctx.presence = p = None
        if want and not p:
            self.ctx.presence = presence.Presence(client, players)
            self.ctx.presence.update(self.ctx.now_playing)

    def _on_discord(self, message, icon: str) -> bool:
        from traykit.services import island
        try:
            island.post(message.title or message.author or "Discord", message.body, "info", "Discord",
                        icon, message.uri,
                        "message-new-instant" if self.ctx.settings.get("discord.sound") else "")
        except island.NotifyError as exc:
            print(f"traykit: discord message not shown: {exc}", file=sys.stderr)
        return False

    def _on_copy(self, text: str) -> bool:
        s = self.ctx.settings
        if s.get("clipboard.clean_urls") and s.is_installed("urlcleaner"):
            result = urlclean.clean(text, self.ctx.url_rules())
            if result and result.removed:
                clipboard.write_text(result.url)
                text = result.url
        if s.is_installed("clipboard") and self.ctx.history.add(text):
            self.ctx.notify("clipboard")
        return False

    def _periodic(self) -> bool:
        self._update_tray()  # timed keep-awake runs out on its own
        return True

    def _on_change(self, what: str) -> None:
        if what in ("features", "keepawake", "clipboard", "modes"):
            self._update_tray()
        if what == "features":
            self._sync_watcher()
        if what in ("features", "discord-settings"):
            self._sync_discord()
        if what in ("features", "discord-settings", "presence"):
            self._sync_presence()

    # Tray menu -------------------------------------------------------
    def _update_tray(self) -> None:
        if not self.tray:
            return
        ctx = self.ctx
        installed = ctx.settings.is_installed
        items: list[sni.MenuItem] = [sni.MenuItem(f"Open {APP_NAME}", self.open_window)]
        if installed("keepawake"):
            awake = ctx.keepawake.active
            items.append(sni.MenuItem("Keep awake", self._toggle_awake, toggle=awake))
            self.tray.set_icon(TRAY_ICON_AWAKE if awake else TRAY_ICON)
        if installed("mixer"):
            items += [sni.MenuItem("Next audio output", self._next_output),
                      sni.MenuItem("Mute microphones", self._mic_mute)]
        if installed("urlcleaner"):
            items.append(sni.MenuItem("Clean link on clipboard", self._clean_clipboard))
        if installed("clipboard") and ctx.history.entries:
            recent = [sni.MenuItem(" ".join(e.text.split())[:50], lambda t=e.text: ctx.copy(t, None))
                      for e in ctx.history.entries[:10]]
            items.append(sni.MenuItem("Recent copies", children=recent))
        if installed("snippets") and ctx.snippets.items:
            from traykit.services import snippets as sn
            subs = [sni.MenuItem(s.title[:50], lambda s=s: ctx.copy(sn.expand(s.text), None))
                    for s in ctx.snippets.items[:20]]
            items.append(sni.MenuItem("Snippets", children=subs))
        if installed("modes"):
            from traykit.core import modes as md
            current = md.active(ctx.settings)
            subs = [sni.MenuItem(m["name"], lambda m=m: self._toggle_mode(m["id"]),
                                 toggle=bool(current and current["id"] == m["id"]))
                    for m in md.all_modes(ctx.settings)]
            subs += [sni.MenuItem(separator=True)] if subs else []
            subs.append(sni.MenuItem("New mode…", lambda: self.open_window("modes")))
            items.append(sni.MenuItem(f"Mode: {current['name']}" if current else "Modes", children=subs))
        pages = [sni.MenuItem(features.BY_KEY[k].title, lambda k=k: self.open_window(k))
                 for k in ctx.settings.data["installed"]]
        if pages:
            items.append(sni.MenuItem("Show", children=pages))
        items += [sni.MenuItem(separator=True), sni.MenuItem("Quit", self.quit)]
        self.tray.set_menu(items)
        self.tray.set_tooltip("Keep awake is on" if ctx.keepawake.active else APP_NAME)

    def _notify(self, text: str) -> None:
        n = Gio.Notification.new(APP_NAME)
        n.set_body(text)
        self.send_notification("traykit-status", n)

    def _toggle_mode(self, mode_id: str) -> None:
        from traykit.core import modes as md
        current = md.active(self.ctx.settings)
        self.ctx.set_mode("" if current and current["id"] == mode_id else mode_id)

    def _toggle_awake(self) -> None:
        try:
            on = self.ctx.keepawake.toggle(self.ctx.settings.get("keepawake.mode"))
            self._notify("Keep awake is on" if on else "Keep awake is off")
        except CommandError as exc:
            self._notify(str(exc))
        self.ctx.notify("keepawake")

    def _next_output(self) -> None:
        try:
            self._notify(f"Playing through {self.ctx.mixer.cycle_output() or 'the only output'}")
        except CommandError as exc:
            self._notify(str(exc))

    def _mic_mute(self) -> None:
        try:
            self._notify("Microphones muted" if self.ctx.mixer.toggle_mic_mute() else "Microphones live")
        except CommandError as exc:
            self._notify(str(exc))

    def _clean_clipboard(self) -> None:
        result = urlclean.clean(clipboard.read_text() or "", self.ctx.url_rules())
        if result is None:
            self._notify("The clipboard holds no link")
        elif not result.removed:
            self._notify("That link has no trackers")
        else:
            clipboard.write_text(result.url)
            self._notify("Removed " + ", ".join(result.removed))

    def _about(self, *_):
        about = Adw.AboutWindow(
            transient_for=self.window, application_name=APP_NAME, version=__version__,
            application_icon=APP_ID, license_type=Gtk.License.GPL_3_0,
            website="https://github.com/Luxinenglish/vorssaint-utils-linux",
            comments="Linux utilities behind one tray icon. An unofficial Linux port based on the "
                     "Vorssaint source code; not affiliated with or endorsed by the Vorssaint project.",
        )
        about.present()


def run_app(show_window: bool = True) -> int:
    app = TraykitApp(show_window)
    argv = [sys.argv[0]] + ([] if show_window else ["--background"])
    return app.run(argv)
