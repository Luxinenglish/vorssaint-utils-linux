// SPDX-License-Identifier: GPL-3.0-or-later
// Traykit Island: a dynamic island in the middle of the GNOME top bar.
//
// This file only loads the island (island.js) and stays as small as possible.
// GNOME Shell keeps a module in memory for the whole session, so a changed
// extension.js needs a new session. The island and its helpers are imported
// with their modification time in the URL: when they change, turning the
// extension off and on (tools/island-reload.sh) runs the new code at once.

import Gio from 'gi://Gio';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const MODULES = ['island.js', 'mpris.js'];

export default class TraykitIslandExtension extends Extension {
    enable() {
        const token = {};
        this._token = token;
        this._load(token).catch(e => logError(e, 'Traykit island'));
    }

    disable() {
        this._token = null;
        this._island?.disable();
        this._island = null;
    }

    _stamp() {
        return MODULES.map(name => {
            const info = this.dir.get_child(name).query_info('time::modified,time::modified-usec',
                Gio.FileQueryInfoFlags.NONE, null);
            return `${info.get_attribute_uint64('time::modified')}.${info.get_attribute_uint32('time::modified-usec')}`;
        }).join('-');
    }

    async _load(token) {
        const v = this._stamp();
        const [island, mpris] = await Promise.all([
            import(`./island.js?v=${v}`),
            import(`./mpris.js?v=${v}`),
        ]);
        if (token !== this._token)
            return; // turned off while loading
        this._island = new island.Island(this, {MprisWatcher: mpris.MprisWatcher});
        this._island.enable();
    }
}
