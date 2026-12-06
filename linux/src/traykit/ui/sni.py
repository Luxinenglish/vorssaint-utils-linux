# SPDX-License-Identifier: GPL-3.0-or-later
"""A tray icon over D-Bus (StatusNotifierItem + com.canonical.dbusmenu).

GTK 4 has no tray API and the AppIndicator library is GTK 3 only, so the two
protocols every Linux tray speaks (KDE, XFCE, Cinnamon, and GNOME through the
AppIndicator extension) are implemented here on Gio alone.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field

from gi.repository import Gio, GLib

ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"

SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
    <signal name="NewIcon"/>
    <signal name="NewTitle"/>
    <signal name="NewToolTip"/>
    <signal name="NewStatus"><arg type="s"/></signal>
  </interface>
</node>
"""

MENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
      <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" direction="in"/><arg type="as" direction="in"/>
      <arg type="a(ia{sv})" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" direction="in"/><arg type="s" direction="in"/>
      <arg type="v" direction="in"/><arg type="u" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/>
    </method>
    <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
    <method name="AboutToShowGroup">
      <arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/>
    </method>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})"/><arg type="a(ias)"/>
    </signal>
    <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
    <signal name="ItemActivationRequested"><arg type="i"/><arg type="u"/></signal>
  </interface>
</node>
"""


@dataclass
class MenuItem:
    label: str = ""
    callback: Callable[[], None] | None = None
    separator: bool = False
    enabled: bool = True
    toggle: bool | None = None  # None: plain item, True/False: checkbox state
    icon: str = ""
    children: list[MenuItem] = field(default_factory=list)


def _props(item: MenuItem) -> dict[str, GLib.Variant]:
    if item.separator:
        return {"type": GLib.Variant("s", "separator")}
    props = {
        "label": GLib.Variant("s", item.label.replace("_", "__")),
        "enabled": GLib.Variant("b", item.enabled),
        "visible": GLib.Variant("b", True),
    }
    if item.icon:
        props["icon-name"] = GLib.Variant("s", item.icon)
    if item.toggle is not None:
        props["toggle-type"] = GLib.Variant("s", "checkmark")
        props["toggle-state"] = GLib.Variant("i", 1 if item.toggle else 0)
    if item.children:
        props["children-display"] = GLib.Variant("s", "submenu")
    return props


class TrayIcon:
    """Publish an icon and a menu; `set_menu` replaces the menu at any time."""

    def __init__(self, app_id: str, title: str, icon_name: str, on_activate: Callable[[], None],
                 icon_theme_path: str = ""):
        self.app_id, self.title, self.icon_name = app_id, title, icon_name
        self.icon_theme_path = icon_theme_path
        self.on_activate = on_activate
        self.tooltip = title
        self._items: dict[int, MenuItem] = {}
        self._root: list[MenuItem] = []
        self._revision = 1
        self._bus: Gio.DBusConnection | None = None
        self._owner_id = 0
        self._registrations: list[int] = []
        self._watch_id = 0
        self.registered = False

    # Public API --------------------------------------------------------
    def start(self) -> None:
        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        sni = Gio.DBusNodeInfo.new_for_xml(SNI_XML).interfaces[0]
        menu = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]
        self._registrations = [
            self._bus.register_object(ITEM_PATH, sni, self._on_item_call, self._on_item_prop, None),
            self._bus.register_object(MENU_PATH, menu, self._on_menu_call, self._on_menu_prop, None),
        ]
        name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self._owner_id = Gio.bus_own_name_on_connection(
            self._bus, name, Gio.BusNameOwnerFlags.NONE, lambda *_: self._register(name), None)
        # Re-register whenever a tray host (re)appears, e.g. after the shell restarts.
        self._watch_id = Gio.bus_watch_name_on_connection(
            self._bus, "org.kde.StatusNotifierWatcher", Gio.BusNameWatcherFlags.NONE,
            lambda *_: self._register(name), lambda *_: setattr(self, "registered", False))

    def stop(self) -> None:
        if not self._bus:
            return
        for reg in self._registrations:
            self._bus.unregister_object(reg)
        if self._owner_id:
            Gio.bus_unown_name(self._owner_id)
        if self._watch_id:
            Gio.bus_unwatch_name(self._watch_id)
        self._registrations, self._owner_id, self._watch_id = [], 0, 0

    def set_menu(self, items: list[MenuItem]) -> None:
        self._root = items
        self._items = {}
        self._index(items)
        self._revision += 1
        self._emit(MENU_PATH, "com.canonical.dbusmenu", "LayoutUpdated",
                   GLib.Variant("(ui)", (self._revision, 0)))

    def set_icon(self, icon_name: str) -> None:
        if icon_name != self.icon_name:
            self.icon_name = icon_name
            self._emit(ITEM_PATH, "org.kde.StatusNotifierItem", "NewIcon", None)

    def set_tooltip(self, text: str) -> None:
        if text != self.tooltip:
            self.tooltip = text
            self._emit(ITEM_PATH, "org.kde.StatusNotifierItem", "NewToolTip", None)

    # Internals ---------------------------------------------------------
    def _index(self, items: list[MenuItem]) -> None:
        for item in items:
            self._items[len(self._items) + 1] = item
            self._index(item.children)

    def _id_of(self, item: MenuItem) -> int:
        return next(i for i, it in self._items.items() if it is item)

    def _register(self, name: str) -> None:
        def done(bus, result):
            try:
                bus.call_finish(result)
                self.registered = True
            except GLib.Error:
                self.registered = False

        self._bus.call("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                       "org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem",
                       GLib.Variant("(s)", (name,)), None, Gio.DBusCallFlags.NONE, 2000, None, done)

    def _emit(self, path, iface, signal, params) -> None:
        if self._bus:
            self._bus.emit_signal(None, path, iface, signal, params)

    def _on_item_prop(self, _bus, _sender, _path, _iface, prop):
        return {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", self.app_id),
            "Title": GLib.Variant("s", self.title),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", self.icon_name),
            "IconThemePath": GLib.Variant("s", self.icon_theme_path),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", (self.icon_name, [], self.title, self.tooltip)),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", MENU_PATH),
        }.get(prop)

    def _on_item_call(self, _bus, _sender, _path, _iface, method, _params, invocation):
        if method in ("Activate", "SecondaryActivate"):
            GLib.idle_add(self.on_activate)
        invocation.return_value(None)

    def _on_menu_prop(self, _bus, _sender, _path, _iface, prop):
        return {
            "Version": GLib.Variant("u", 3),
            "TextDirection": GLib.Variant("s", "ltr"),
            "Status": GLib.Variant("s", "normal"),
            "IconThemePath": GLib.Variant("as", []),
        }.get(prop)

    def _layout(self, item_id: int, children: list[MenuItem], depth: int):
        props = {"children-display": GLib.Variant("s", "submenu")} if item_id == 0 else \
            _props(self._items[item_id])
        kids = []
        if depth != 0:
            for child in children:
                cid = self._id_of(child)
                kids.append(GLib.Variant("(ia{sv}av)", self._layout(cid, child.children, depth - 1)))
        return (item_id, props, kids)

    def _on_menu_call(self, _bus, _sender, _path, _iface, method, params, invocation):
        if method == "GetLayout":
            parent, depth, _names = params.unpack()
            children = self._root if parent == 0 else self._items.get(parent, MenuItem()).children
            invocation.return_value(GLib.Variant("(u(ia{sv}av))",
                                                 (self._revision, self._layout(parent, children, depth))))
        elif method == "GetGroupProperties":
            ids, _names = params.unpack()
            ids = ids or list(self._items)
            result = [(i, _props(self._items[i])) for i in ids if i in self._items]
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (result,)))
        elif method == "GetProperty":
            item_id, name = params.unpack()
            value = _props(self._items[item_id]).get(name) if item_id in self._items else None
            invocation.return_value(GLib.Variant("(v)", (value or GLib.Variant("s", ""),)))
        elif method == "Event":
            item_id, event, _data, _ts = params.unpack()
            self._fire(item_id, event)
            invocation.return_value(None)
        elif method == "EventGroup":
            events = params.unpack()[0]
            for item_id, event, _data, _ts in events:
                self._fire(item_id, event)
            invocation.return_value(GLib.Variant("(ai)", ([],)))
        elif method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
        elif method == "AboutToShowGroup":
            invocation.return_value(GLib.Variant("(aiai)", ([], [])))
        else:
            invocation.return_value(None)

    def _fire(self, item_id: int, event: str) -> None:
        item = self._items.get(item_id)
        if event == "clicked" and item and item.callback and item.enabled:
            GLib.idle_add(lambda: item.callback() and False)
