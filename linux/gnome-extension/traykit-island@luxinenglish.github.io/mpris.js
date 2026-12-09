// SPDX-License-Identifier: GPL-3.0-or-later
// Media players over MPRIS: follows every org.mpris.MediaPlayer2.* name on the
// session bus and reports the one worth showing (the playing one, else the
// last one that changed).

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

const PREFIX = 'org.mpris.MediaPlayer2.';
const PATH = '/org/mpris/MediaPlayer2';
const PLAYER = 'org.mpris.MediaPlayer2.Player';

function unpackMeta(variant) {
    const meta = variant ? variant.recursiveUnpack() : {};
    const artist = meta['xesam:artist'];
    return {
        title: meta['xesam:title'] ?? '',
        artist: Array.isArray(artist) ? artist.join(', ') : (artist ?? ''),
        album: meta['xesam:album'] ?? '',
        artUrl: meta['mpris:artUrl'] ?? '',
        length: Number(meta['mpris:length'] ?? 0),   // microseconds
        trackId: String(meta['mpris:trackid'] ?? ''),
        url: String(meta['xesam:url'] ?? ''),
    };
}

class Player {
    constructor(busName, onChange) {
        this.busName = busName;
        this.onChange = onChange;
        this.status = 'Stopped';
        this.meta = unpackMeta(null);
        this.identity = busName.slice(PREFIX.length).split('.')[0];
        this.touched = 0;
        this.proxy = null;
        Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION, Gio.DBusProxyFlags.GET_INVALIDATED_PROPERTIES, null,
            busName, PATH, PLAYER, null, (_o, res) => {
                try {
                    this.proxy = Gio.DBusProxy.new_for_bus_finish(res);
                } catch (e) {
                    return;
                }
                this._signal = this.proxy.connect('g-properties-changed', () => this._read());
                this._read();
            });
    }

    _read() {
        const status = this.proxy.get_cached_property('PlaybackStatus');
        this.status = status ? status.unpack() : 'Stopped';
        this.meta = unpackMeta(this.proxy.get_cached_property('Metadata'));
        this.touched = GLib.get_monotonic_time();
        this.onChange(this);
    }

    get playing() {
        return this.status === 'Playing';
    }

    call(method) {
        this.proxy?.call(method, null, Gio.DBusCallFlags.NONE, 2000, null, null);
    }

    /** Position in microseconds; Position is never announced, so it is asked for. */
    position(callback) {
        if (!this.proxy)
            return;
        this.proxy.call('org.freedesktop.DBus.Properties.Get',
            new GLib.Variant('(ss)', [PLAYER, 'Position']), Gio.DBusCallFlags.NONE, 1000, null,
            (p, res) => {
                try {
                    callback(Number(p.call_finish(res).deepUnpack()[0].unpack()));
                } catch (e) {
                    callback(-1);
                }
            });
    }

    destroy() {
        if (this.proxy && this._signal)
            this.proxy.disconnect(this._signal);
        this.proxy = null;
    }
}

export class MprisWatcher {
    constructor(onChange) {
        this.onChange = onChange;
        this.players = new Map();
        this._bus = Gio.DBus.session;
        this._sub = this._bus.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus',
            'NameOwnerChanged', '/org/freedesktop/DBus', null, Gio.DBusSignalFlags.NONE,
            (_c, _s, _p, _i, _sig, params) => {
                const [name, , newOwner] = params.deepUnpack();
                if (!name.startsWith(PREFIX))
                    return;
                if (newOwner)
                    this._add(name);
                else
                    this._remove(name);
            });
        this._bus.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'ListNames',
            null, null, Gio.DBusCallFlags.NONE, -1, null, (c, res) => {
                try {
                    const [names] = c.call_finish(res).deepUnpack();
                    names.filter(n => n.startsWith(PREFIX)).forEach(n => this._add(n));
                } catch (e) {
                    logError(e, 'Traykit Island: cannot list media players');
                }
            });
    }

    _add(name) {
        if (!this.players.has(name))
            this.players.set(name, new Player(name, p => this._changed(p)));
    }

    _remove(name) {
        this.players.get(name)?.destroy();
        this.players.delete(name);
        this.onChange(this.current, null);
    }

    _changed(player) {
        this.onChange(this.current, player);
    }

    /** The playing player, else the most recently changed one that has a title. */
    get current() {
        const all = [...this.players.values()].filter(p => p.proxy);
        const playing = all.filter(p => p.playing).sort((a, b) => b.touched - a.touched);
        if (playing.length)
            return playing[0];
        const titled = all.filter(p => p.meta.title).sort((a, b) => b.touched - a.touched);
        return titled[0] ?? null;
    }

    destroy() {
        this._bus.signal_unsubscribe(this._sub);
        for (const p of this.players.values())
            p.destroy();
        this.players.clear();
    }
}
