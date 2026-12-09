// Test driver: opens the island in a headless GNOME Shell and saves screenshots
// into $TRAYKIT_ISLAND_SHOTS, then writes a "result" file.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const FAKE_TRAYKIT = `<node>
  <interface name="io.github.luxinenglish.Traykit.Island">
    <property name="KeepAwake" type="b" access="read"/>
    <property name="Features" type="as" access="read"/>
    <property name="Modes" type="s" access="read"/>
    <method name="SetMode"><arg type="s" direction="in" name="id"/></method>
    <method name="NowPlaying"><arg type="a{sv}" direction="in" name="track"/></method>
  </interface>
</node>`;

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
        await wait(120);
        await shot('4-card-opening'); // growing out of the pill
        await wait(1400);
        await shot('4-card');
        if (!island._claude.visible || island._claude.text !== '✳ 42%')
            throw new Error(`Claude's usage shows "${island._claude.text}", not 42%`);
        if (island.menu.box.scale_y !== 1 || island._cardBox.get_children().some(c => c.visible && c.opacity !== 255))
            throw new Error('the card did not finish opening');
        island.menu.close(true);
        await wait(120);
        if (!island.menu.isOpen)
            throw new Error('the card closed at once, without folding back');
        await shot('4-card-closing');
        await wait(500);
        if (island.menu.isOpen)
            throw new Error('the card did not close after folding back');
        island._stopTimer(false);
        await wait(300);

        // The clock sits inside the pill, and the pill is centred on the screen.
        const clock = Main.panel.statusArea.dateMenu.container;
        if (!island._pill.contains(clock))
            throw new Error('the clock is not inside the island');
        const [x] = island.get_transformed_position();
        const middle = x + island.width / 2;
        const screen = global.stage.width / 2;
        if (Math.abs(middle - screen) > 4)
            throw new Error(`island centred at ${middle}, screen middle is ${screen}`);
        // The clock is a label only: no hover, no GNOME menu; its shortcut opens the island.
        const dateMenu = Main.panel.statusArea.dateMenu;
        if (dateMenu.reactive || dateMenu.track_hover)
            throw new Error('the clock still reacts to the pointer');
        Main.panel.toggleCalendar();
        await wait(800);
        if (!island.menu.isOpen || dateMenu.menu.isOpen)
            throw new Error('the calendar shortcut did not open the island');
        island.menu.close();
        await wait(500);

        // A real click on the time opens the island, not GNOME's calendar.
        const pointer = Clutter.get_default_backend().get_default_seat()
            .create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        const [cx, cy] = clock.get_transformed_position();
        const now = () => GLib.get_monotonic_time();
        pointer.notify_absolute_motion(now(), cx + clock.width / 2, cy + clock.height / 2);
        await wait(300);
        pointer.notify_button(now(), Clutter.BUTTON_PRIMARY, Clutter.ButtonState.PRESSED);
        pointer.notify_button(now(), Clutter.BUTTON_PRIMARY, Clutter.ButtonState.RELEASED);
        await wait(800);
        if (!island.menu.isOpen || dateMenu.menu.isOpen)
            throw new Error(`a click on the time: island ${island.menu.isOpen}, calendar ${dateMenu.menu.isOpen}`);
        island.menu.close();
        pointer.notify_absolute_motion(now(), 5, 400);
        await wait(500);

        // The volume keys: GNOME's popup carries the level, the island follows it
        // even when the mixer heard nothing (Bluetooth headsets).
        {
            const realSink = island._sink;
            // No sound server in a headless shell: a stand-in output that never hears a change.
            island._sink ??= {volume: 0, is_muted: false, change_is_muted() {}, push_volume() {}};
            Main.osdWindowManager.showAll(new Gio.ThemedIcon({name: 'audio-volume-medium-symbolic'}),
                null, 0.37, 1);
            await wait(300);
            if (island._pillLabel.text !== '37%')
                throw new Error(`volume keys: the island shows ${island._pillLabel.text}, not 37%`);
            island.menu.open();
            await wait(300);
            if (island._volLabel.text !== '37%')
                throw new Error(`volume keys: the card shows ${island._volLabel.text}, not 37%`);
            island.menu.close();
            await wait(300);
            island._sink = realSink;
            island._osdVolume = null;
        }

        // A message over D-Bus grows the pill, then shows in the card with
        // GNOME's own notifications.
        const backups = new MessageTray.Source({title: 'Backups', iconName: 'drive-harddisk-symbolic'});
        Main.messageTray.add(backups);
        backups.addNotification(new MessageTray.Notification({source: backups,
            title: 'Backup finished', body: 'All 1,204 files are saved.'}));
        await wait(700);
        await shot('5a-app-notification');
        if (!island._bubble?.visible || island._bubbleTitle.text !== 'Backup finished')
            throw new Error('an app notification did not drop down under the pill');
        if (Main.messageTray._banner)
            throw new Error('GNOME showed its own banner on top of the island');
        // Closing a menu in the middle of the bar must not let banners back in.
        island.menu.open();
        await wait(300);
        island.menu.close();
        await wait(300);
        if (!Main.messageTray.bannerBlocked)
            throw new Error('GNOME banners came back after the card closed');
        await new Promise((resolve, reject) => Gio.DBus.session.call(
            'io.github.luxinenglish.TraykitIsland', '/io/github/luxinenglish/TraykitIsland',
            'io.github.luxinenglish.TraykitIsland', 'Notify',
            new GLib.Variant('(ssss)', ['Claude', 'Tests pass', 'The island now merges the clock.', 'done']),
            null, Gio.DBusCallFlags.NONE, 3000, null, (bus, res) => {
                try {
                    bus.call_finish(res);
                    resolve();
                } catch (e) {
                    reject(e);
                }
            }));
        await wait(90);
        await shot('5-message-opening'); // halfway out of the pill
        await wait(600);
        await shot('5-message');
        if (!island._bubble?.visible)
            throw new Error('the message did not drop down under the pill');
        if (island._bubble.y < island.get_transformed_position()[1] + island.height)
            throw new Error('the message bubble is not under the pill');
        await wait(4800);

        // Post: a message with a picture and a link (what the Discord filter sends).
        const picture = GLib.getenv('TRAYKIT_ISLAND_PICTURE');
        await new Promise((resolve, reject) => Gio.DBus.session.call(
            'io.github.luxinenglish.TraykitIsland', '/io/github/luxinenglish/TraykitIsland',
            'io.github.luxinenglish.TraykitIsland', 'Post',
            new GLib.Variant('(a{sv})', [{
                app: new GLib.Variant('s', 'Discord'),
                title: new GLib.Variant('s', 'Dr.TableBasse'),
                body: new GLib.Variant('s', 'on lance la partie ?'),
                icon: new GLib.Variant('s', picture ?? ''),
                uri: new GLib.Variant('s', 'discord://-/channels/@me/1'),
            }]), null, Gio.DBusCallFlags.NONE, 3000, null, (bus, res) => {
                try {
                    bus.call_finish(res);
                    resolve();
                } catch (e) {
                    reject(e);
                }
            }));
        await wait(600);
        await shot('5b-post');
        if (island._bubbleTitle.text !== 'Dr.TableBasse' || !island._bubbleAction)
            throw new Error('Post did not show its message with a link');
        if (picture && !island._bubbleIcon.gicon?.get_file)
            throw new Error('Post did not show its picture');
        island._hideBubble(true);
        await wait(300);
        island.menu.open();
        await wait(1500);
        await shot('6-notifications');
        const titles = island._notifications().map(n => n.title);
        if (!titles.includes('Tests pass') || !titles.includes('Backup finished'))
            throw new Error(`notifications in the card: ${titles}`);
        island.menu.close();
        await wait(500);

        // Modes, from a stand-in Traykit on the bus: a button each in the card;
        // the active one decides what drops down.
        const state = {active: '', modes: [{id: 'work1', name: 'Work', icon: 'computer-symbolic',
            notifications: 'allowed', apps: ['Claude'], keep_awake: false}]};
        const fake = Gio.DBusExportedObject.wrapJSObject(FAKE_TRAYKIT, {
            get KeepAwake() {
                return false;
            },
            get Features() {
                return ['modes'];
            },
            get Modes() {
                return JSON.stringify(state);
            },
            NowPlaying(track) {
                state.track = Object.fromEntries(Object.entries(track).map(([k, v]) => [k, v.deepUnpack()]));
            },
            SetMode(id) {
                state.active = id;
                fake.emit_property_changed('Modes', new GLib.Variant('s', JSON.stringify(state)));
            },
        });
        fake.export(Gio.DBus.session, '/io/github/luxinenglish/Traykit');
        const owner = Gio.bus_own_name_on_connection(Gio.DBus.session, 'io.github.luxinenglish.Traykit',
            Gio.BusNameOwnerFlags.NONE, null, null);
        await wait(1500);
        island.menu.open();
        await wait(900);
        // The track reaches Traykit, for its Discord music status.
        if (state.track?.title !== 'Midnight City' || state.track?.artist !== 'M83' || !state.track?.length)
            throw new Error(`the island told Traykit: ${JSON.stringify(state.track)}`);
        const buttons = island._modesRow.get_children();
        if (!island._modesRow.visible || buttons.length !== 2)
            throw new Error(`modes in the card: ${island._modesRow.visible}, ${buttons.length} buttons`);
        buttons[0].emit('clicked', 1);
        await wait(700);
        await shot('7-modes');
        if (island._activeMode()?.id !== 'work1' || !island._modesRow.get_children()[0].has_style_class_name('checked'))
            throw new Error('a click on a mode did not turn it on');
        island.menu.close();
        await wait(600);
        if (!island._modeIcon.visible)
            throw new Error('the pill does not show the active mode');
        island._hideBubble(true);
        island.postMessage('Backups', 'Held back', 'Work allows Claude only', 'info');
        await wait(300);
        if (island._bubble.visible)
            throw new Error('the Work mode let a message from another app drop down');
        island.postMessage('Claude', 'Let through', 'Claude is allowed in Work', 'done');
        await wait(300);
        if (!island._bubble.visible || island._bubbleTitle.text !== 'Let through')
            throw new Error('the Work mode held back an allowed app');
        island._hideBubble(true);
        state.active = '';
        fake.emit_property_changed('Modes', new GLib.Variant('s', JSON.stringify(state)));
        await wait(400);
        Gio.bus_unown_name(owner);
        fake.unexport();
        await wait(300);

        // Turning the island off gives the clock back to the top bar.
        const uuid = 'traykit-island@luxinenglish.github.io';
        const before = island.constructor;
        Main.extensionManager.disableExtension(uuid);
        await wait(800);
        if (Main.messageTray.bannerBlocked)
            throw new Error('GNOME banners stay blocked after the island is off');
        if (clock.get_parent() !== Main.panel._centerBox || !dateMenu.reactive)
            throw new Error('the clock did not go back to the top bar as it was');

        // A changed island.js runs on the next enable, without a new session.
        const file = Gio.File.new_for_path(`${Main.extensionManager.lookup(uuid).path}/island.js`);
        const info = new Gio.FileInfo();
        info.set_modification_date_time(GLib.DateTime.new_now_utc().add_seconds(5));
        file.set_attributes_from_info(info, Gio.FileQueryInfoFlags.NONE, null);
        Main.extensionManager.enableExtension(uuid);
        await wait(1500);
        const again = Main.panel.statusArea[uuid];
        if (!again?._pill.contains(clock))
            throw new Error('the clock did not come back into the island');
        if (again.constructor === before)
            throw new Error('the island did not reload its code');
        write('result', 'OK');
    }

    disable() {}
}
