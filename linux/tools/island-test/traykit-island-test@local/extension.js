// Test driver: opens the island in a headless GNOME Shell and saves screenshots
// into $TRAYKIT_ISLAND_SHOTS, then writes a "result" file.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const OUT = GLib.getenv('TRAYKIT_ISLAND_SHOTS');

function write(name, text) {
    GLib.file_set_contents(`${OUT}/${name}`, text);
}

function shot(name) {
    return new Promise(resolve => {
        const file = Gio.File.new_for_path(`${OUT}/${name}.png`);
        const stream = file.replace(null, false, Gio.FileCreateFlags.NONE, null);
        new Shell.Screenshot().screenshot(false, stream, (s, res) => {
            try {
                s.screenshot_finish(res);
            } catch (e) {
                write(`${name}.error`, String(e));
            }
            stream.close(null);
            resolve();
        });
    });
}

const wait = ms => new Promise(r => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
    r();
    return GLib.SOURCE_REMOVE;
}));

export default class TestDriver extends Extension {
    enable() {
        this._run().catch(e => write('result', `FAIL ${e}\n${e.stack}`));
    }

    async _run() {
        await wait(4000);
        if (Main.overview.visible)
            Main.overview.hide();
        await wait(1500);
        const island = Main.panel.statusArea['traykit-island@luxinenglish.github.io'];
        if (!island)
            throw new Error('island not in the top bar');
        await shot('1-pill');
        island._flash('audio-volume-medium-symbolic', '60%', 0.6);
        await wait(400);
        await shot('2-alert');
        await wait(2200);
        island._startTimer(5);
        await wait(1200);
        await shot('3-timer');
        island.menu.open();
        await wait(1500);
        await shot('4-card');
        island.menu.close();
        island._stopTimer(false);
        write('result', 'OK');
    }

    disable() {}
}
