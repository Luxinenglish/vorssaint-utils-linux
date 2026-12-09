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
        await wait(800);

        // The clock sits inside the pill, and the pill is centred on the screen.
        const clock = Main.panel.statusArea.dateMenu.container;
        if (!island._pill.contains(clock))
            throw new Error('the clock is not inside the island');
        const [x] = island.get_transformed_position();
        const middle = x + island.width / 2;
        const screen = global.stage.width / 2;
        if (Math.abs(middle - screen) > 4)
            throw new Error(`island centred at ${middle}, screen middle is ${screen}`);
        Main.panel.statusArea.dateMenu.menu.open();
        await wait(1500);
        await shot('5-calendar');
        if (island.menu.isOpen)
            throw new Error('a click on the clock opened the island too');
        Main.panel.statusArea.dateMenu.menu.close();
        await wait(500);

        // Turning the island off gives the clock back to the top bar.
        const uuid = 'traykit-island@luxinenglish.github.io';
        Main.extensionManager.disableExtension(uuid);
        await wait(800);
        if (clock.get_parent() !== Main.panel._centerBox)
            throw new Error('the clock did not go back to the top bar');
        Main.extensionManager.enableExtension(uuid);
        await wait(800);
        if (!Main.panel.statusArea[uuid]?._pill.contains(clock))
            throw new Error('the clock did not come back into the island');
        write('result', 'OK');
    }

    disable() {}
}
