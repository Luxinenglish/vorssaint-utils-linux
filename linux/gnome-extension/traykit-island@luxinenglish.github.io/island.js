// SPDX-License-Identifier: GPL-3.0-or-later
// Traykit Island: a dynamic island in the middle of the GNOME top bar.
//
// Compact, it shows what is going on: the track playing with a small
// equalizer, a running timer, keep awake and a muted microphone. It grows for
// a moment to show a change (volume, a new track, the charger, a timer that
// ends) and opens into a card with the player, volume, battery, timers, quick
// toggles and recent copies.
//
// Music, volume, microphone, battery and timers work on their own. Keep awake,
// switching the audio output, cleaning links and recent copies come from the
// Traykit app over D-Bus when it runs.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import Soup from 'gi://Soup?version=3.0';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';
import * as Volume from 'resource:///org/gnome/shell/ui/status/volume.js';

// extension.js imports this file afresh whenever it changes, so turning the
// extension off and on runs the new code without logging out. It passes the
// other modules in, for the same reason.

const TRAYKIT_NAME = 'io.github.luxinenglish.Traykit';
const TRAYKIT_PATH = '/io/github/luxinenglish/Traykit';
const TRAYKIT_IFACE = 'io.github.luxinenglish.Traykit.Island';
const ALERT_MS = 1800;
const MESSAGE_MS = 4500;
const BUBBLE_LINGER_MS = 1500;
// The bubble is the island's motion: it plays even with GNOME's animations off.
const ALWAYS = {animationRequired: true};

// Anything on the session bus (the Traykit MCP server, a script) can post a
// message to the island: it grows to show it, and the card keeps it with the
// other notifications.
const ISLAND_NAME = 'io.github.luxinenglish.TraykitIsland';
const ISLAND_PATH = '/io/github/luxinenglish/TraykitIsland';
const ISLAND_XML = `<node>
  <interface name="io.github.luxinenglish.TraykitIsland">
    <method name="Notify">
      <arg type="s" name="app" direction="in"/>
      <arg type="s" name="title" direction="in"/>
      <arg type="s" name="body" direction="in"/>
      <arg type="s" name="kind" direction="in"/>
    </method>
    <!-- app, title, body, kind; icon: a local picture file; uri: opened on click;
         sound: a sound theme name played with it -->
    <method name="Post">
      <arg type="a{sv}" name="fields" direction="in"/>
    </method>
  </interface>
</node>`;
const KIND_ICONS = {
    info: 'dialog-information-symbolic',
    done: 'emblem-ok-symbolic',
    question: 'dialog-question-symbolic',
    warning: 'dialog-warning-symbolic',
    error: 'dialog-error-symbolic',
};
const TIMERS = [1, 5, 15, 25];
const NOTIFICATIONS_SHOWN = 4;

/** Plain text from a notification body that may hold a little markup. */
function plain(text, markup) {
    let t = text;
    if (markup) {
        t = t.replace(/<[^>]*>/g, '').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
            .replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&amp;/g, '&');
    }
    return t.replace(/\s+/g, ' ').trim();
}

/** "now", "5 min" or the time of day. */
function ago(datetime) {
    if (!datetime)
        return '';
    const now = GLib.DateTime.new_now_local();
    const minutes = Math.floor(now.difference(datetime) / 60e6);
    if (minutes < 1)
        return 'now';
    if (minutes < 60)
        return `${minutes} min`;
    return datetime.to_local().format('%H:%M');
}

function formatTime(us) {
    if (!(us > 0))
        return '0:00';
    const s = Math.floor(us / 1e6);
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = String(s % 60).padStart(2, '0');
    return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

function icon(name, size = 16) {
    return new St.Icon({icon_name: name, icon_size: size});
}

function roundButton(iconName, label, onClick, size = 16) {
    const button = new St.Button({
        style_class: 'traykit-island-round', can_focus: true, accessible_name: label,
        child: icon(iconName, size),
    });
    button.connect('clicked', onClick);
    return button;
}

/** A horizontal level: a track with a fill, sized in pixels. */
class Level {
    /** A thin bar; with no width it takes the room its row leaves it. */
    constructor(width = null, styleClass = 'traykit-island-level') {
        this.fraction = 0;
        this.actor = new St.Widget({style_class: styleClass, y_align: Clutter.ActorAlign.CENTER,
            x_expand: width === null});
        if (width !== null)
            this.actor.width = width;
        this.fill = new St.Widget({style_class: `${styleClass}-fill`, width: 0});
        this.actor.add_child(this.fill);
        this.actor.connect('notify::width', () => this._update());
    }

    set(fraction) {
        this.fraction = Math.max(0, Math.min(1, fraction));
        this._update();
    }

    _update() {
        this.fill.width = Math.round(this.actor.width * this.fraction);
    }
}

// Each fresh load of this module (see extension.js) registers its class under
// a new GType name: GObject never forgets a name once it is taken.
globalThis.__traykitIslandGeneration = (globalThis.__traykitIslandGeneration ?? 0) + 1;
const GENERATION = globalThis.__traykitIslandGeneration;

const IslandButton = GObject.registerClass({GTypeName: `TraykitIslandButton${GENERATION}`},
class IslandButton extends PanelMenu.Button {
    _init(extension, modules) {
        super._init(0.5, 'Traykit Island', false);
        this._ext = extension;
        this._modules = modules;
        this._signals = [];
        this._sources = new Set();
        this._alertSource = 0;
        this._timerEnd = 0;
        this._player = null;
        this._artUri = '';
        this._traykit = null;
        this._soup = new Soup.Session({timeout: 10});

        this.add_style_class_name('traykit-island-button');
        this._buildPill();
        this._buildCard();

        this.connect('destroy', () => this._cleanup());
        this.connect('scroll-event', (_a, event) => this._onScroll(event));
        this.menu.connect('open-state-changed', (_m, open) => this._onMenuOpen(open));

        this._mixer = Volume.getMixerControl();
        this._connect(this._mixer, 'default-sink-changed', () => this._bindSink());
        this._connect(this._mixer, 'default-source-changed', () => this._bindSource());
        this._connect(this._mixer, 'state-changed', () => {
            this._bindSink();
            this._bindSource();
        });
        this._bindSink();
        this._bindSource();

        this._mpris = new this._modules.MprisWatcher((current, changed) => this._onPlayer(current, changed));
        this._watchBattery();
        this._watchTraykit();
        this._watchNotifications();
        this._watchClaudeUsage();
        this._renderPill();
    }

    /**
     * Take GNOME's clock into the pill, so the clock and the island are one
     * centred shape. Clicking the time still opens the calendar and the
     * notifications; clicking the rest of the pill opens the island.
     */
    adoptClock(container, button) {
        this._clockSlot = container;
        this._clockButton = button;
        // The clock is only a label here: no hover, no focus, no GNOME menu.
        // Clicks fall through to the island.
        this._clockState = {reactive: button.reactive, can_focus: button.can_focus,
            track_hover: button.track_hover};
        button.menu?.close();
        button.reactive = false;
        button.can_focus = false;
        button.track_hover = false;
        container.add_style_class_name('traykit-island-clock-slot');
        this._pill.insert_child_at_index(container, 0);
        this._pill.add_style_class_name('has-clock');
        this._renderPill();
    }

    /** Give the clock back before the pill goes away. */
    releaseClock() {
        const container = this._clockSlot;
        this._clockSlot = null;
        if (this._clockButton && this._clockState)
            Object.assign(this._clockButton, this._clockState);
        this._clockButton = null;
        if (container && container.get_parent() === this._pill) {
            this._pill.remove_child(container);
            container.remove_style_class_name('traykit-island-clock-slot');
        }
        this._pill.remove_style_class_name('has-clock');
        return container;
    }

    // Helpers -----------------------------------------------------------------
    _connect(obj, signal, callback) {
        const id = obj.connect(signal, callback);
        this._signals.push([obj, id]);
        return id;
    }

    _timeout(ms, callback) {
        const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            const again = callback();
            if (!again)
                this._sources.delete(id);
            return again ? GLib.SOURCE_CONTINUE : GLib.SOURCE_REMOVE;
        });
        this._sources.add(id);
        return id;
    }

    _clearTimeout(id) {
        if (id && this._sources.has(id)) {
            GLib.source_remove(id);
            this._sources.delete(id);
        }
        return 0;
    }

    // Compact pill ------------------------------------------------------------
    _buildPill() {
        this._pill = new St.BoxLayout({style_class: 'traykit-island-pill', y_align: Clutter.ActorAlign.CENTER});
        this._pillArt = new St.Widget({style_class: 'traykit-island-pill-art', visible: false});
        this._pillIcon = icon('media-playback-start-symbolic', 14);
        this._pillIcon.visible = false;
        this._pillLabel = new St.Label({style_class: 'traykit-island-pill-label',
            y_align: Clutter.ActorAlign.CENTER, visible: false});
        this._pillLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._pillLevel = new Level(70, 'traykit-island-pill-level');
        this._pillLevel.actor.visible = false;
        this._eq = new St.BoxLayout({style_class: 'traykit-island-eq', visible: false,
            y_align: Clutter.ActorAlign.CENTER});
        this._eqBars = [0, 1, 2, 3].map(() => {
            const bar = new St.Widget({style_class: 'traykit-island-eq-bar', height: 4,
                y_align: Clutter.ActorAlign.END});
            this._eq.add_child(bar);
            return bar;
        });
        this._awakeIcon = icon('weather-clear-symbolic', 14);
        this._micIcon = icon('microphone-disabled-symbolic', 14);
        this._timerIcon = icon('alarm-symbolic', 14);
        this._modeIcon = icon('computer-symbolic', 14);
        for (const i of [this._awakeIcon, this._micIcon, this._timerIcon, this._modeIcon]) {
            i.visible = false;
            i.add_style_class_name('traykit-island-pill-indicator');
        }
        this._dot = new St.Widget({style_class: 'traykit-island-dot', y_align: Clutter.ActorAlign.CENTER});
        for (const child of [this._pillArt, this._pillIcon, this._pillLabel, this._pillLevel.actor, this._eq,
            this._timerIcon, this._modeIcon, this._awakeIcon, this._micIcon, this._dot])
            this._pill.add_child(child);
        this.add_child(this._pill);
    }

    _renderPill() {
        if (this._destroyed)
            return;
        if (this._alertSource)
            return; // an alert owns the pill until it times out
        this._pill.remove_style_class_name('alert');
        this._pillIcon.visible = false;
        this._pillLevel.actor.visible = false;
        const p = this._player;
        const playing = p?.playing && p.meta.title;
        const timerLeft = this._timerEnd ? this._timerEnd - GLib.get_monotonic_time() : 0;

        this._pillArt.visible = Boolean(playing && this._artUri);
        if (playing && !this._artUri) {
            this._pillIcon.icon_name = 'audio-x-generic-symbolic';
            this._pillIcon.visible = true;
        }
        let text = '';
        if (timerLeft > 0)
            text = formatTime(timerLeft);
        else if (playing)
            text = p.meta.title;
        this._pillLabel.text = text;
        this._pillLabel.visible = Boolean(text);
        this._eq.visible = Boolean(playing);
        this._timerIcon.visible = timerLeft > 0;
        this._awakeIcon.visible = this._traykitProp('KeepAwake');
        const mode = this._activeMode();
        this._modeIcon.visible = Boolean(mode);
        if (mode)
            this._modeIcon.icon_name = mode.icon;
        this._micIcon.visible = Boolean(this._source?.is_muted);
        this._dot.visible = !this._clockSlot && !this._pillLabel.visible && !this._eq.visible && !this._awakeIcon.visible &&
            !this._modeIcon.visible &&
            !this._micIcon.visible && !this._pillIcon.visible;
        this._animateEq(Boolean(playing));
    }

    _animateEq(on) {
        if (on && !this._eqSource) {
            this._eqSource = this._timeout(220, () => {
                for (const bar of this._eqBars) {
                    bar.ease({height: 3 + Math.round(Math.random() * 11), duration: 200,
                        mode: Clutter.AnimationMode.EASE_OUT_QUAD});
                }
                return true;
            });
        } else if (!on && this._eqSource) {
            this._eqSource = this._clearTimeout(this._eqSource);
            for (const bar of this._eqBars)
                bar.height = 4;
        }
    }

    /** Grow the pill for a moment to show a change. */
    _flash(iconName, text, fraction = null, ms = ALERT_MS) {
        if (this._destroyed)
            return;
        if (this.menu.isOpen)
            return;
        this._alertSource = this._clearTimeout(this._alertSource);
        this._pill.add_style_class_name('alert');
        this._pillArt.visible = false;
        this._eq.visible = false;
        this._dot.visible = false;
        for (const i of [this._awakeIcon, this._micIcon, this._timerIcon, this._modeIcon])
            i.visible = false;
        this._pillIcon.icon_name = iconName;
        this._pillIcon.visible = true;
        this._pillLabel.text = text;
        this._pillLabel.visible = Boolean(text);
        this._pillLevel.actor.visible = fraction !== null;
        if (fraction !== null)
            this._pillLevel.set(fraction);
        this._pill.opacity = 180;
        this._pill.ease({opacity: 255, duration: 150, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        this._alertSource = this._timeout(ms, () => {
            this._alertSource = 0;
            this._renderPill();
            return false;
        });
    }

    // Expanded card -----------------------------------------------------------
    _buildCard() {
        this.menu.actor.add_style_class_name('traykit-island-menu');
        const item = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false});
        item.add_style_class_name('traykit-island-item');
        const card = new St.BoxLayout({vertical: true, style_class: 'traykit-island-card', x_expand: true});
        item.add_child(card);
        this.menu.addMenuItem(item);
        this._cardBox = card;
        this._wrapMenuClose();

        // Header: time, date, battery
        const header = new St.BoxLayout({style_class: 'traykit-island-header'});
        this._clock = new St.Label({style_class: 'traykit-island-clock'});
        this._date = new St.Label({style_class: 'traykit-island-date', y_align: Clutter.ActorAlign.END,
            x_expand: true});
        this._battery = new St.Label({style_class: 'traykit-island-battery', y_align: Clutter.ActorAlign.END});
        header.add_child(this._clock);
        header.add_child(this._date);
        // Claude's usage (the 5-hour session limit), saved by Claude Code's status line.
        this._claude = new St.Label({style_class: 'traykit-island-claude', y_align: Clutter.ActorAlign.END,
            visible: false});
        header.add_child(this._claude);
        header.add_child(this._battery);
        card.add_child(header);

        // Notifications (GNOME's, shown here instead of the calendar menu)
        this._notifs = new St.BoxLayout({vertical: true,
            style_class: 'traykit-island-section traykit-island-notifs', visible: false});
        card.add_child(this._notifs);

        // Music
        this._music = new St.BoxLayout({vertical: true, style_class: 'traykit-island-section'});
        const row = new St.BoxLayout({style_class: 'traykit-island-music'});
        this._art = new St.Widget({style_class: 'traykit-island-art'});
        this._artFallback = icon('audio-x-generic-symbolic', 32);
        this._art.add_child(this._artFallback);
        const text = new St.BoxLayout({vertical: true, x_expand: true, y_align: Clutter.ActorAlign.CENTER,
            style_class: 'traykit-island-music-text'});
        this._title = new St.Label({style_class: 'traykit-island-title'});
        this._artist = new St.Label({style_class: 'traykit-island-artist'});
        this._playerName = new St.Label({style_class: 'traykit-island-player'});
        for (const l of [this._title, this._artist, this._playerName]) {
            l.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            text.add_child(l);
        }
        row.add_child(this._art);
        row.add_child(text);
        this._music.add_child(row);

        const progress = new St.BoxLayout({style_class: 'traykit-island-progress', x_expand: true});
        this._pos = new St.Label({style_class: 'traykit-island-time', text: '0:00',
            y_align: Clutter.ActorAlign.CENTER});
        this._progress = new Level();
        this._len = new St.Label({style_class: 'traykit-island-time end', text: '0:00',
            y_align: Clutter.ActorAlign.CENTER});
        progress.add_child(this._pos);
        progress.add_child(this._progress.actor);
        progress.add_child(this._len);
        this._music.add_child(progress);

        const controls = new St.BoxLayout({style_class: 'traykit-island-controls',
            x_align: Clutter.ActorAlign.CENTER});
        controls.add_child(roundButton('media-skip-backward-symbolic', 'Previous',
            () => this._player?.call('Previous')));
        this._playButton = roundButton('media-playback-start-symbolic', 'Play or pause',
            () => this._player?.call('PlayPause'), 22);
        this._playButton.add_style_class_name('big');
        controls.add_child(this._playButton);
        controls.add_child(roundButton('media-skip-forward-symbolic', 'Next',
            () => this._player?.call('Next')));
        this._music.add_child(controls);
        card.add_child(this._music);
        this._noMusic = new St.Label({text: 'Nothing playing', style_class: 'traykit-island-empty'});
        card.add_child(this._noMusic);

        // Volume
        const vol = new St.BoxLayout({style_class: 'traykit-island-section traykit-island-volume'});
        this._volIcon = new St.Button({style_class: 'traykit-island-round small', child: icon('audio-volume-high-symbolic'),
            accessible_name: 'Mute'});
        this._volIcon.connect('clicked', () => this._toggleMute());
        this._slider = new Slider(0);
        this._slider.x_expand = true;
        this._sliderChanging = false;
        this._slider.connect('notify::value', () => this._onSlider());
        this._volLabel = new St.Label({style_class: 'traykit-island-vol-label', y_align: Clutter.ActorAlign.CENTER});
        vol.add_child(this._volIcon);
        vol.add_child(this._slider);
        vol.add_child(this._volLabel);
        card.add_child(vol);

        // Quick toggles
        const toggles = new St.BoxLayout({style_class: 'traykit-island-toggles'});
        this._awakeToggle = this._toggle('weather-clear-symbolic', 'Awake', () => this._setAwake());
        this._micToggle = this._toggle('microphone-sensitivity-muted-symbolic', 'Mic', () => {
            if (this._source)
                this._source.change_is_muted(!this._source.is_muted);
        });
        this._outputToggle = this._toggle('audio-speakers-symbolic', 'Output', () => this._traykitCall(
            'NextOutput', null, r => r && this._flash('audio-speakers-symbolic', r.deepUnpack()[0])));
        this._linkToggle = this._toggle('edit-clear-symbolic', 'Link', () => this._traykitCall(
            'CleanClipboardLink', null, r => {
                const removed = r?.deepUnpack()[0];
                Main.notify('Traykit', removed ? `Removed ${removed}` : 'No tracker in the copied link');
            }));
        this._appToggle = this._toggle('utilities-terminal-symbolic', 'Traykit', () => this._openTraykit(''));
        for (const t of [this._awakeToggle, this._micToggle, this._outputToggle, this._linkToggle, this._appToggle])
            toggles.add_child(t);
        card.add_child(toggles);

        // Modes (made in Traykit): one click turns one on, a second click turns it off.
        this._modesRow = new St.BoxLayout({style_class: 'traykit-island-modes', visible: false});
        card.add_child(this._modesRow);

        // Timers
        const timers = new St.BoxLayout({style_class: 'traykit-island-section traykit-island-timers'});
        timers.add_child(icon('alarm-symbolic'));
        this._timerLabel = new St.Label({text: 'Timer', x_expand: true, y_align: Clutter.ActorAlign.CENTER,
            style_class: 'traykit-island-timer-label'});
        timers.add_child(this._timerLabel);
        for (const minutes of TIMERS) {
            const b = new St.Button({label: `${minutes}m`, style_class: 'traykit-island-chip', can_focus: true});
            b.connect('clicked', () => this._startTimer(minutes));
            timers.add_child(b);
        }
        this._timerCancel = new St.Button({style_class: 'traykit-island-chip', child: icon('window-close-symbolic', 14),
            accessible_name: 'Cancel timer', visible: false});
        this._timerCancel.connect('clicked', () => this._stopTimer(false));
        timers.add_child(this._timerCancel);
        card.add_child(timers);

        // Recent copies (from Traykit)
        this._copies = new St.BoxLayout({vertical: true, style_class: 'traykit-island-section traykit-island-copies'});
        card.add_child(this._copies);
    }

    _toggle(iconName, label, onClick) {
        const box = new St.BoxLayout({vertical: true});
        box.add_child(icon(iconName, 18));
        box.add_child(new St.Label({text: label, style_class: 'traykit-island-toggle-label',
            x_align: Clutter.ActorAlign.CENTER}));
        const button = new St.Button({style_class: 'traykit-island-toggle', child: box, can_focus: true,
            x_expand: true, accessible_name: label});
        button.connect('clicked', onClick);
        return button;
    }

    _onMenuOpen(open) {
        this._posSource = this._clearTimeout(this._posSource);
        if (!open)
            return;
        this._alertSource = this._clearTimeout(this._alertSource);
        this._hideBubble(true);
        this._renderPill();
        this._renderCard();
        this._updatePosition();
        this._posSource = this._timeout(1000, () => {
            this._renderClock();
            this._updatePosition();
            return true;
        });
        this._loadCopies();
        this._renderNotifications();
        this._renderClaude();
        this._unfoldCard();
    }

    // Card motion -------------------------------------------------------------
    /** The card's frame, folded into the pill: as wide as it, flat, tucked under it. */
    _cardFolded() {
        const [, width] = this.menu.box.get_preferred_width(-1);
        const ratio = Math.max(0.15, Math.min(1, this._pill.width / Math.max(1, width)));
        return {scale_x: ratio, scale_y: 0.12, translation_y: -Math.round(this.height * 0.6)};
    }

    /** Open: the card grows out of the pill, then its sections slide in one after another. */
    _unfoldCard() {
        const box = this.menu.box;
        this._cardClosing = false;
        box.remove_all_transitions();
        box.set_pivot_point(0.5, 0);
        box.set({opacity: 0, ...this._cardFolded()});
        box.ease({opacity: 255, duration: 160, mode: Clutter.AnimationMode.EASE_OUT_QUAD, ...ALWAYS});
        box.ease({scale_x: 1, scale_y: 1, translation_y: 0, duration: 560,
            mode: Clutter.AnimationMode.EASE_OUT_EXPO, ...ALWAYS});
        const sections = this._cardBox.get_children().filter(c => c.visible);
        sections.forEach((section, i) => {
            section.remove_all_transitions();
            section.set({opacity: 0, translation_y: -10});
            section.ease({opacity: 255, translation_y: 0, delay: 90 + i * 40, duration: 380,
                mode: Clutter.AnimationMode.EASE_OUT_CUBIC, ...ALWAYS});
        });
        this._bumpPill();
    }

    /** Close: the sections fade, the card folds back up into the pill, then the menu really closes. */
    _wrapMenuClose() {
        const menu = this.menu;
        const close = menu.close.bind(menu);
        menu.close = animate => {
            if (!menu.isOpen || this._destroyed || !animate || !menu.box.mapped) {
                this._cardClosing = false;
                close(animate);
                return;
            }
            if (this._cardClosing)
                return;
            this._cardClosing = true;
            const box = menu.box;
            for (const section of this._cardBox.get_children()) {
                section.remove_all_transitions();
                section.ease({opacity: 0, translation_y: -6, duration: 120,
                    mode: Clutter.AnimationMode.EASE_IN_QUAD, ...ALWAYS});
            }
            box.remove_all_transitions();
            box.ease({opacity: 0, delay: 140, duration: 160, mode: Clutter.AnimationMode.EASE_IN_QUAD, ...ALWAYS});
            box.ease({...this._cardFolded(), duration: 300, mode: Clutter.AnimationMode.EASE_IN_CUBIC, ...ALWAYS,
                onComplete: () => {
                    if (!this._cardClosing)
                        return; // opened again on the way
                    this._cardClosing = false;
                    close(0);
                    box.set({opacity: 255, scale_x: 1, scale_y: 1, translation_y: 0});
                    for (const section of this._cardBox.get_children())
                        section.set({opacity: 255, translation_y: 0});
                }});
        };
    }

    _renderClock() {
        const now = GLib.DateTime.new_now_local();
        this._clock.text = now.format('%H:%M');
        // Short names when Claude's usage shares the line.
        this._date.text = now.format(this._claude?.visible ? '  %a %e %b' : '  %A %e %B');
    }

    _renderCard() {
        if (this._destroyed)
            return;
        this._renderClock();
        const p = this._player;
        const hasMusic = Boolean(p?.meta.title);
        this._music.visible = hasMusic;
        this._noMusic.visible = !hasMusic;
        if (hasMusic) {
            this._title.text = p.meta.title;
            this._artist.text = p.meta.artist || p.meta.album || '';
            this._playerName.text = p.identity;
            this._len.text = formatTime(p.meta.length);
            this._playButton.child.icon_name = p.playing ? 'media-playback-pause-symbolic'
                : 'media-playback-start-symbolic';
        }
        this._renderVolume();
        const running = Boolean(this._traykit?.g_name_owner);
        for (const t of [this._awakeToggle, this._outputToggle, this._linkToggle])
            t.reactive = running;
        for (const t of [this._awakeToggle, this._outputToggle, this._linkToggle])
            t.opacity = running ? 255 : 110;
        this._setChecked(this._awakeToggle, this._traykitProp('KeepAwake'));
        this._renderModes();
        this._setChecked(this._micToggle, Boolean(this._source?.is_muted));
        this._renderTimer();
    }

    _setChecked(button, on) {
        if (on)
            button.add_style_class_name('checked');
        else
            button.remove_style_class_name('checked');
    }

    _updatePosition() {
        const p = this._player;
        if (!p?.meta.title)
            return;
        p.position(us => {
            if (us < 0)
                return;
            this._pos.text = formatTime(us);
            this._progress.set(p.meta.length ? us / p.meta.length : 0);
        });
    }

    // Music -------------------------------------------------------------------
    _onPlayer(current, changed) {
        if (this._destroyed)
            return;
        const previous = this._player;
        const prevTitle = this._lastTitle;
        this._player = current;
        this._lastTitle = current?.meta.title ?? '';
        this._loadArt(current?.meta.artUrl ?? '');
        this._reportTrack();
        if (current && current === changed && current.playing && this._lastTitle && this._lastTitle !== prevTitle &&
            previous !== undefined)
            this._flash('emblem-music-symbolic', [current.meta.title, current.meta.artist].filter(Boolean).join(' — '));
        this._renderPill();
        if (this.menu.isOpen)
            this._renderCard();
    }

    _setArt(uri) {
        if (this._destroyed)
            return;
        this._artUri = uri;
        const style = uri ? `background-image: url("${uri}");` : '';
        this._art.style = style;
        this._pillArt.style = style;
        this._artFallback.visible = !uri;
        this._renderPill();
    }

    _loadArt(url) {
        if (url === this._artRequested)
            return;
        this._artRequested = url;
        if (!url || url.startsWith('file://')) {
            this._setArt(url);
            return;
        }
        if (!/^https?:\/\//.test(url)) {
            this._setArt('');
            return;
        }
        const dir = GLib.build_filenamev([GLib.get_user_cache_dir(), 'traykit-island']);
        GLib.mkdir_with_parents(dir, 0o700);
        const path = GLib.build_filenamev([dir, GLib.compute_checksum_for_string(GLib.ChecksumType.SHA1, url, -1)]);
        const file = Gio.File.new_for_path(path);
        if (file.query_exists(null)) {
            this._setArt(file.get_uri());
            return;
        }
        this._setArt('');
        const message = Soup.Message.new('GET', url);
        if (!message)
            return;
        this._soup.send_and_read_async(message, GLib.PRIORITY_DEFAULT, null, (session, res) => {
            try {
                const bytes = session.send_and_read_finish(res);
                if (message.get_status() !== Soup.Status.OK || this._artRequested !== url)
                    return;
                file.replace_contents(bytes.toArray(), null, false, Gio.FileCreateFlags.PRIVATE, null);
                this._setArt(file.get_uri());
            } catch (e) {
                // No artwork is fine.
            }
        });
    }

    // Volume and microphone ---------------------------------------------------
    _bindSink() {
        if (this._destroyed)
            return;
        if (this._sink && this._sinkSignals)
            this._sinkSignals.forEach(id => this._sink.disconnect(id));
        this._sink = this._mixer.get_default_sink();
        this._osdVolume = null;
        this._sinkSignals = this._sink ? [
            this._sink.connect('notify::volume', () => this._onVolume()),
            this._sink.connect('notify::is-muted', () => this._onVolume()),
        ] : [];
        this._renderVolume();
    }

    _bindSource() {
        if (this._destroyed)
            return;
        if (this._source && this._sourceSignals)
            this._sourceSignals.forEach(id => this._source.disconnect(id));
        this._source = this._mixer.get_default_source();
        this._sourceSignals = this._source ? [
            this._source.connect('notify::is-muted', () => {
                this._flash(this._source.is_muted ? 'microphone-disabled-symbolic'
                    : 'audio-input-microphone-symbolic', this._source.is_muted ? 'Microphone off' : 'Microphone on');
                this._renderPill();
                if (this.menu.isOpen)
                    this._renderCard();
            }),
        ] : [];
    }

    _volumeFraction() {
        if (!this._sink)
            return 0;
        if (this._osdVolume)
            return this._osdVolume.level;
        return this._sink.volume / this._mixer.get_vol_max_norm();
    }

    _isMuted() {
        return this._osdVolume ? this._osdVolume.muted : Boolean(this._sink?.is_muted);
    }

    _toggleMute() {
        if (!this._sink)
            return;
        const level = this._volumeFraction(), muted = !this._isMuted();
        this._sink.change_is_muted(muted);
        if (this._osdVolume)
            this._osdVolume = {level, muted};
        this._renderVolume();
    }

    _volumeIcon() {
        const f = this._volumeFraction();
        if (!this._sink || this._isMuted() || f <= 0)
            return 'audio-volume-muted-symbolic';
        return f < 0.34 ? 'audio-volume-low-symbolic' : f < 0.67 ? 'audio-volume-medium-symbolic'
            : 'audio-volume-high-symbolic';
    }

    _renderVolume() {
        if (this._destroyed)
            return;
        const f = this._volumeFraction();
        this._sliderChanging = true;
        this._slider.value = Math.min(1, f);
        this._sliderChanging = false;
        this._volLabel.text = `${Math.round(f * 100)}%`;
        this._volIcon.child.icon_name = this._volumeIcon();
    }

    _onVolume() {
        if (this._destroyed)
            return;
        this._osdVolume = null; // a real change from the sound server: trust it again
        this._showVolume();
    }

    /**
     * GNOME shows its volume popup (the volume keys): take the level from it.
     * Some outputs, Bluetooth headsets with their own volume among them, change
     * without the sound server telling anyone, so the mixer alone goes stale.
     */
    onVolumeOsd(level, muted) {
        if (this._destroyed || !this._sink)
            return;
        this._osdVolume = {level: Math.max(0, level), muted};
        this._showVolume();
    }

    _showVolume() {
        if (this.menu.isOpen) {
            this._renderVolume();
            return;
        }
        const f = this._isMuted() ? 0 : this._volumeFraction();
        this._flash(this._volumeIcon(), `${Math.round(f * 100)}%`, f);
    }

    _onSlider() {
        if (this._sliderChanging || !this._sink)
            return;
        const max = this._mixer.get_vol_max_norm();
        const muted = this._isMuted();
        this._osdVolume = null;
        this._sink.volume = Math.round(this._slider.value * max);
        if (muted && this._slider.value > 0)
            this._sink.change_is_muted(false);
        this._sink.push_volume();
        this._volLabel.text = `${Math.round(this._slider.value * 100)}%`;
        this._volIcon.child.icon_name = this._volumeIcon();
    }

    _onScroll(event) {
        if (!this._sink)
            return Clutter.EVENT_PROPAGATE;
        const dir = event.get_scroll_direction();
        let delta = 0;
        if (dir === Clutter.ScrollDirection.UP)
            delta = 0.05;
        else if (dir === Clutter.ScrollDirection.DOWN)
            delta = -0.05;
        else if (dir === Clutter.ScrollDirection.SMOOTH)
            delta = -event.get_scroll_delta()[1] * 0.05;
        if (!delta)
            return Clutter.EVENT_PROPAGATE;
        const max = this._mixer.get_vol_max_norm();
        const value = Math.max(0, Math.min(1, this._volumeFraction() + delta));
        this._osdVolume = null;
        this._sink.volume = Math.round(value * max);
        this._sink.push_volume();
        return Clutter.EVENT_STOP;
    }

    // Claude usage ------------------------------------------------------------
    _watchClaudeUsage() {
        this._claudeFile = Gio.File.new_for_path(GLib.build_filenamev([GLib.get_user_cache_dir(), 'traykit',
            'claude-usage.json']));
        try {
            this._claudeMonitor = this._claudeFile.get_parent().monitor_directory(Gio.FileMonitorFlags.NONE, null);
            this._claudeMonitor.connect('changed', (_m, file) => {
                if (file.get_basename() === 'claude-usage.json')
                    this._renderClaude();
            });
        } catch (e) {
            this._claudeMonitor = null; // no cache folder yet: read when the card opens
        }
        this._renderClaude();
    }

    /** The 5-hour use in percent, or null when Claude Code never told us. */
    _claudeUsage() {
        try {
            const [, bytes] = this._claudeFile.load_contents(null);
            const limits = JSON.parse(new TextDecoder().decode(bytes)).rate_limits ?? {};
            const session = limits.five_hour;
            if (typeof session?.used_percentage !== 'number')
                return null;
            const reset = Number(session.resets_at) || 0;
            const now = Date.now() / 1000;
            const used = reset && reset < now ? 0 : session.used_percentage; // the window has started over
            return {used: Math.round(used), week: limits.seven_day?.used_percentage};
        } catch (e) {
            return null;
        }
    }

    _renderClaude() {
        if (this._destroyed || !this._claude)
            return;
        const usage = this._claudeUsage();
        this._claude.visible = usage !== null;
        this._renderClock();
        if (!usage)
            return;
        this._claude.text = `✳ ${usage.used}%`;
        this._claude.style_class = `traykit-island-claude${usage.used >= 90 ? ' high' : usage.used >= 70 ? ' mid' : ''}`;
    }

    // Battery -----------------------------------------------------------------
    _watchBattery() {
        Gio.DBusProxy.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, null, 'org.freedesktop.UPower',
            '/org/freedesktop/UPower/devices/DisplayDevice', 'org.freedesktop.UPower.Device', null, (_o, res) => {
                try {
                    this._upower = Gio.DBusProxy.new_for_bus_finish(res);
                } catch (e) {
                    return;
                }
                this._connect(this._upower, 'g-properties-changed', () => this._onBattery(true));
                this._onBattery(false);
            });
    }

    _onBattery(announce) {
        if (this._destroyed)
            return;
        const get = name => this._upower.get_cached_property(name)?.unpack();
        if (!get('IsPresent')) {
            this._battery.text = '';
            return;
        }
        const pct = Math.round(get('Percentage') ?? 0);
        const state = get('State');           // 1 charging, 2 discharging, 4 full
        const charging = state === 1 || state === 4;
        this._battery.text = `${charging ? '⚡ ' : ''}${pct}%`;
        if (announce && this._lastCharging !== undefined && charging !== this._lastCharging) {
            this._flash(charging ? 'battery-full-charging-symbolic' : 'battery-good-symbolic',
                `${pct}% ${charging ? 'charging' : 'on battery'}`, pct / 100);
        }
        this._lastCharging = charging;
    }

    // Timers ------------------------------------------------------------------
    _startTimer(minutes) {
        this._timerEnd = GLib.get_monotonic_time() + minutes * 60 * 1e6;
        this._timerSource = this._clearTimeout(this._timerSource);
        this._timerSource = this._timeout(1000, () => {
            if (GLib.get_monotonic_time() >= this._timerEnd) {
                this._stopTimer(true);
                return false;
            }
            this._renderPill();
            if (this.menu.isOpen)
                this._renderTimer();
            return true;
        });
        this._renderTimer();
        this._renderPill();
        this.menu.close();
    }

    _stopTimer(finished) {
        this._timerEnd = 0;
        this._timerSource = this._clearTimeout(this._timerSource);
        this._renderTimer();
        this._renderPill();
        if (finished) {
            this._flash('alarm-symbolic', 'Time is up');
            Main.notify('Traykit Island', 'Your timer is done');
            global.display.get_sound_player().play_from_theme('complete', 'Timer finished', null);
        }
    }

    _renderTimer() {
        if (this._destroyed)
            return;
        const left = this._timerEnd ? this._timerEnd - GLib.get_monotonic_time() : 0;
        this._timerLabel.text = left > 0 ? `Timer · ${formatTime(left)}` : 'Timer';
        this._timerCancel.visible = left > 0;
    }

    // Traykit -----------------------------------------------------------------
    _watchTraykit() {
        Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_AUTO_START, null, TRAYKIT_NAME,
            TRAYKIT_PATH, TRAYKIT_IFACE, null, (_o, res) => {
                try {
                    this._traykit = Gio.DBusProxy.new_for_bus_finish(res);
                } catch (e) {
                    return;
                }
                this._connect(this._traykit, 'g-properties-changed', (_p, changed) => {
                    const values = changed.deepUnpack();
                    if ('KeepAwake' in values)
                        this._flash('weather-clear-symbolic', values.KeepAwake.unpack() ? 'Keep awake on' : 'Keep awake off');
                    if ('Modes' in values)
                        this._onModes();
                    this._renderPill();
                    if (this.menu.isOpen)
                        this._renderCard();
                });
                this._connect(this._traykit, 'notify::g-name-owner', () => {
                    this._reportedTrack = null; // a new Traykit: tell it what plays
                    this._reportTrack();
                    this._renderPill();
                    if (this.menu.isOpen)
                        this._renderCard();
                });
                this._lastMode = this._activeMode()?.id ?? '';
                this._reportTrack();
                this._renderPill();
            });
    }

    // Music for Traykit (its Discord music status) ------------------------------
    /** Tell Traykit what plays; players in a sandbox (Deezer's snap) only answer GNOME Shell. */
    _reportTrack() {
        if (this._destroyed || !this._traykit?.g_name_owner)
            return;
        const p = this._player;
        const key = p ? [p.identity, p.meta.trackId, p.meta.title, p.meta.artist, p.playing].join('\u0001') : '';
        if (key === this._reportedTrack)
            return;
        this._reportedTrack = key;
        const send = position => {
            if (this._destroyed || !this._traykit?.g_name_owner)
                return;
            const track = p ? {
                player: new GLib.Variant('s', p.identity), title: new GLib.Variant('s', p.meta.title),
                artist: new GLib.Variant('s', p.meta.artist), album: new GLib.Variant('s', p.meta.album),
                art: new GLib.Variant('s', p.meta.artUrl), url: new GLib.Variant('s', p.meta.url),
                length: new GLib.Variant('x', Math.max(0, Math.round(p.meta.length))),
                position: new GLib.Variant('x', Math.max(0, Math.round(position))),
                playing: new GLib.Variant('b', p.playing),
            } : {title: new GLib.Variant('s', '')};
            this._traykit.call('NowPlaying', new GLib.Variant('(a{sv})', [track]), Gio.DBusCallFlags.NONE,
                3000, null, (proxy, res) => {
                    try {
                        proxy.call_finish(res);
                    } catch (e) {
                        this._reportedTrack = null; // an older Traykit, or busy: try with the next change
                    }
                });
        };
        if (p?.playing && p.proxy)
            p.position(send);
        else
            send(0);
    }

    // Modes -------------------------------------------------------------------
    /** Traykit's modes: {active, modes: [{id, name, icon, notifications, apps, keep_awake}]}. */
    _modes() {
        if (!this._traykit?.g_name_owner)
            return {active: '', modes: []};
        try {
            const data = JSON.parse(this._traykit.get_cached_property('Modes')?.unpack() || '{}');
            return {active: data.active || '', modes: Array.isArray(data.modes) ? data.modes : []};
        } catch (e) {
            return {active: '', modes: []};
        }
    }

    _activeMode() {
        const {active, modes} = this._modes();
        return active ? modes.find(m => m.id === active) ?? null : null;
    }

    /** Whether a message from this app drops down under the active mode. */
    _modeAllows(...names) {
        const mode = this._activeMode();
        if (!mode || mode.notifications === 'all')
            return true;
        if (mode.notifications === 'none')
            return false;
        const allowed = (mode.apps ?? []).map(a => String(a).toLowerCase());
        return names.some(n => n && allowed.includes(String(n).toLowerCase()));
    }

    _onModes() {
        const mode = this._activeMode();
        const id = mode?.id ?? '';
        if (id !== this._lastMode) {
            const before = this._modes().modes.find(m => m.id === this._lastMode);
            this._lastMode = id;
            if (mode)
                this._flash(mode.icon, mode.name);
            else
                this._flash(before?.icon ?? 'view-paged-symbolic', `${before?.name ?? 'Mode'} off`);
        }
        this._renderPill();
        if (this.menu.isOpen)
            this._renderModes();
    }

    _renderModes() {
        const row = this._modesRow;
        if (!row)
            return;
        row.destroy_all_children();
        const installed = this._traykit?.get_cached_property('Features')?.deepUnpack() ?? [];
        const {active, modes} = this._modes();
        row.visible = Boolean(this._traykit?.g_name_owner) && installed.includes('modes');
        if (!row.visible)
            return;
        for (const mode of modes) {
            const box = new St.BoxLayout({style_class: 'traykit-island-mode-box'});
            box.add_child(icon(mode.icon, 16));
            box.add_child(new St.Label({text: mode.name, y_align: Clutter.ActorAlign.CENTER,
                style_class: 'traykit-island-mode-label'}));
            const button = new St.Button({style_class: 'traykit-island-mode', child: box, can_focus: true,
                accessible_name: mode.name});
            this._setChecked(button, mode.id === active);
            button.connect('clicked', () => this._traykitCall('SetMode',
                new GLib.Variant('(s)', [mode.id === active ? '' : mode.id])));
            row.add_child(button);
        }
        const add = new St.Button({style_class: 'traykit-island-mode add', can_focus: true,
            child: icon('list-add-symbolic', 16), accessible_name: 'New mode'});
        add.connect('clicked', () => this._openTraykit('modes'));
        row.add_child(add);
    }

    _traykitProp(name) {
        if (!this._traykit?.g_name_owner)
            return false;
        return Boolean(this._traykit.get_cached_property(name)?.unpack());
    }

    _traykitCall(method, params, callback = null) {
        if (!this._traykit?.g_name_owner) {
            this._openTraykit('');
            return;
        }
        this._traykit.call(method, params, Gio.DBusCallFlags.NONE, 5000, null, (p, res) => {
            let result = null;
            try {
                result = p.call_finish(res);
            } catch (e) {
                Main.notify('Traykit', e.message);
            }
            callback?.(result);
        });
    }

    _setAwake() {
        this._traykitCall('SetKeepAwake', new GLib.Variant('(b)', [!this._traykitProp('KeepAwake')]));
    }

    _openTraykit(page) {
        this.menu.close();
        if (this._traykit?.g_name_owner) {
            this._traykitCall('OpenWindow', new GLib.Variant('(s)', [page]));
            return;
        }
        try {
            GLib.spawn_command_line_async('traykit');
        } catch (e) {
            Main.notify('Traykit Island', 'Install the Traykit app for keep awake, outputs and clipboard history.');
        }
    }

    _loadCopies() {
        this._copies.destroy_all_children();
        this._copies.visible = false;
        if (!this._traykit?.g_name_owner)
            return;
        this._traykit.call('RecentCopies', new GLib.Variant('(i)', [3]), Gio.DBusCallFlags.NONE, 2000, null,
            (p, res) => {
                let texts = [];
                try {
                    [texts] = p.call_finish(res).deepUnpack();
                } catch (e) {
                    return;
                }
                this._copies.destroy_all_children();
                this._copies.visible = texts.length > 0;
                if (!texts.length)
                    return;
                this._copies.add_child(new St.Label({text: 'Recent copies', style_class: 'traykit-island-heading'}));
                for (const t of texts) {
                    const label = new St.Label({text: t.replace(/\s+/g, ' ').slice(0, 80)});
                    label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
                    const b = new St.Button({child: label, style_class: 'traykit-island-copy', x_expand: true,
                        can_focus: true});
                    b.connect('clicked', () => {
                        St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, t);
                        this.menu.close();
                        this._flash('edit-copy-symbolic', 'Copied');
                    });
                    this._copies.add_child(b);
                }
            });
    }

    // Notifications -------------------------------------------------------------
    /** A bubble that drops down under the pill for a few seconds. */
    _showBubble(iconName, title, body, kind = 'info', {gicon = null, onClick = null} = {}) {
        if (this.menu.isOpen)
            return; // the card lists it already
        if (!this._bubble) {
            this._bubble = new St.Button({style_class: 'traykit-island-bubble', reactive: true,
                can_focus: false, track_hover: true, visible: false});
            const row = new St.BoxLayout({style_class: 'traykit-island-bubble-row'});
            this._bubbleIcon = new St.Icon({icon_size: 22, style_class: 'traykit-island-bubble-icon',
                y_align: Clutter.ActorAlign.START});
            const text = new St.BoxLayout({vertical: true, x_expand: true});
            this._bubbleTitle = new St.Label({style_class: 'traykit-island-bubble-title'});
            this._bubbleTitle.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            this._bubbleBody = new St.Label({style_class: 'traykit-island-bubble-body'});
            this._bubbleBody.clutter_text.line_wrap = true;
            this._bubbleBody.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
            this._bubbleBody.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            text.add_child(this._bubbleTitle);
            text.add_child(this._bubbleBody);
            row.add_child(this._bubbleIcon);
            row.add_child(text);
            this._bubbleRow = row;
            this._bubble.set_child(row);
            this._bubble.set_pivot_point(0.5, 0);
            this._bubble.connect('clicked', () => {
                const action = this._bubbleAction;
                this._hideBubble(true);
                if (action)
                    action();
                else
                    this.menu.open();
            });
            // Under the pointer the bubble stays; it leaves a moment after the pointer does.
            this._bubble.connect('notify::hover', () => {
                if (this._bubbleHiding)
                    return;
                this._bubbleSource = this._clearTimeout(this._bubbleSource);
                if (!this._bubble.hover)
                    this._armBubble(BUBBLE_LINGER_MS);
            });
            Main.layoutManager.addTopChrome(this._bubble);
        }
        const fill = () => {
            this._bubble.style_class = `traykit-island-bubble ${KIND_ICONS[kind] || kind === 'app' ? kind : 'info'}`;
            this._bubbleAction = onClick;
            if (gicon) {
                this._bubbleIcon.gicon = gicon;
                this._bubbleIcon.icon_size = 32;
            } else {
                this._bubbleIcon.icon_name = iconName;
                this._bubbleIcon.icon_size = 22;
            }
            this._bubbleTitle.text = title;
            this._bubbleBody.text = body;
            this._bubbleBody.visible = Boolean(body);
        };

        const bubble = this._bubble, row = this._bubbleRow;
        if (bubble.visible && !this._bubbleHiding) {
            // Already down: swap the words with a quick cross-fade and a soft nudge.
            row.remove_all_transitions();
            row.ease({opacity: 0, translation_y: -3, duration: 110, mode: Clutter.AnimationMode.EASE_IN_QUAD, ...ALWAYS,
                onComplete: () => {
                    fill();
                    this._placeBubble(true);
                    row.translation_y = 4;
                    row.ease({opacity: 255, translation_y: 0, duration: 240,
                        mode: Clutter.AnimationMode.EASE_OUT_CUBIC, ...ALWAYS});
                }});
            bubble.ease({scale_x: 1.025, scale_y: 1.025, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD, ...ALWAYS,
                onComplete: () => bubble.ease({scale_x: 1, scale_y: 1, duration: 380,
                    mode: Clutter.AnimationMode.EASE_OUT_BACK, ...ALWAYS})});
        } else {
            // Grow out of the pill: narrow and flat at first, then open down to full size.
            this._bubbleHiding = false;
            bubble.remove_all_transitions();
            row.remove_all_transitions();
            fill();
            bubble.show();
            this._placeBubble(false);
            const folded = this._bubbleFolded();
            bubble.set({opacity: 0, ...folded});
            row.set({opacity: 0, translation_y: -6});
            bubble.ease({opacity: 255, duration: 180, mode: Clutter.AnimationMode.EASE_OUT_QUAD, ...ALWAYS});
            bubble.ease({scale_x: 1, scale_y: 1, translation_y: 0, duration: 520,
                mode: Clutter.AnimationMode.EASE_OUT_EXPO, ...ALWAYS});
            row.ease({opacity: 255, translation_y: 0, delay: 140, duration: 320,
                mode: Clutter.AnimationMode.EASE_OUT_CUBIC, ...ALWAYS});
            this._bumpPill();
        }
        this._armBubble(MESSAGE_MS);
    }

    _armBubble(ms) {
        this._bubbleSource = this._clearTimeout(this._bubbleSource);
        this._bubbleSource = this._timeout(ms, () => {
            this._bubbleSource = 0;
            if (this._bubble?.hover)
                return false; // leaves when the pointer does
            this._hideBubble(false);
            return false;
        });
    }

    /** Where the bubble sits: centred under the pill, inside the screen. */
    _placeBubble(animate) {
        const bubble = this._bubble;
        const [, width] = bubble.get_preferred_width(-1);
        const [x, y] = this.get_transformed_position();
        const monitor = Main.layoutManager.primaryMonitor;
        const left = Math.round(x + this.width / 2 - width / 2);
        const bx = Math.max(monitor.x + 8, Math.min(left, monitor.x + monitor.width - width - 8));
        const by = Math.round(y + this.height + 6);
        if (animate)
            bubble.ease({x: bx, y: by, duration: 240, mode: Clutter.AnimationMode.EASE_OUT_CUBIC, ...ALWAYS});
        else
            bubble.set_position(bx, by);
    }

    /** The bubble folded into the pill: as wide as the pill, flat, tucked under it. */
    _bubbleFolded() {
        const bubble = this._bubble;
        const [, width] = bubble.get_preferred_width(-1);
        const ratio = Math.max(0.2, Math.min(1, this._pill.width / Math.max(1, width)));
        return {scale_x: ratio, scale_y: 0.3, translation_y: -Math.round(this.height * 0.75)};
    }

    /** The pill gives a little push as a message drops out of it. */
    _bumpPill() {
        const pill = this._pill;
        pill.set_pivot_point(0.5, 0.5);
        pill.remove_transition('scale-x');
        pill.remove_transition('scale-y');
        pill.ease({scale_x: 1.06, scale_y: 1.06, duration: 140, mode: Clutter.AnimationMode.EASE_OUT_QUAD, ...ALWAYS,
            onComplete: () => pill.ease({scale_x: 1, scale_y: 1, duration: 420,
                mode: Clutter.AnimationMode.EASE_OUT_BACK, ...ALWAYS})});
    }

    _hideBubble(now) {
        this._bubbleSource = this._clearTimeout(this._bubbleSource);
        const bubble = this._bubble, row = this._bubbleRow;
        if (!bubble?.visible)
            return;
        bubble.remove_all_transitions();
        row.remove_all_transitions();
        const reset = () => {
            bubble.hide();
            bubble.set({opacity: 255, scale_x: 1, scale_y: 1, translation_y: 0});
            row.set({opacity: 255, translation_y: 0});
            this._bubbleHiding = false;
        };
        if (now) {
            reset();
            return;
        }
        // Fold back up into the pill: the words go first, then the bubble.
        this._bubbleHiding = true;
        row.ease({opacity: 0, translation_y: -4, duration: 140, mode: Clutter.AnimationMode.EASE_IN_QUAD, ...ALWAYS});
        bubble.ease({opacity: 0, delay: 120, duration: 220, mode: Clutter.AnimationMode.EASE_IN_QUAD, ...ALWAYS});
        bubble.ease({...this._bubbleFolded(), duration: 360, mode: Clutter.AnimationMode.EASE_IN_OUT_CUBIC, ...ALWAYS,
            onComplete: () => {
                if (this._bubbleHiding)
                    reset();
            }});
    }

    /** A message sent over D-Bus: drop it under the pill, keep it in the card. */
    postMessage(app, title, body, kind, {icon = '', uri = '', sound = ''} = {}) {
        if (this._destroyed)
            return;
        const iconName = KIND_ICONS[kind] ?? KIND_ICONS.info;
        app = app || 'Claude';
        title = title || app;
        const picture = icon && GLib.path_is_absolute(icon) && GLib.file_test(icon, GLib.FileTest.EXISTS)
            ? new Gio.FileIcon({file: Gio.File.new_for_path(icon)}) : null;
        const open = uri ? () => this._launchUri(uri) : null;
        const drop = this._modeAllows(app);
        if (drop)
            this._showBubble(iconName, title, body, picture ? 'app' : kind, {gicon: picture, onClick: open});
        if (drop && /^[a-z0-9-]{1,64}$/.test(sound))
            global.display.get_sound_player().play_from_theme(sound, title, null);
        let source = this._messageSources.get(app);
        if (!source) {
            source = new MessageTray.Source({title: app, iconName});
            source.connect('destroy', () => this._messageSources?.delete(app));
            Main.messageTray.add(source);
            this._messageSources.set(app, source);
        }
        // Low urgency: the island shows it, GNOME does not add a banner on top.
        const notification = new MessageTray.Notification({source, title, body,
            gicon: picture ?? new Gio.ThemedIcon({name: iconName}), urgency: MessageTray.Urgency.LOW});
        if (open)
            notification.connect('activated', open);
        source.addNotification(notification);
    }

    _launchUri(uri) {
        try {
            Gio.AppInfo.launch_default_for_uri(uri, global.create_app_launch_context(0, -1));
        } catch (e) {
            logError(e, 'Traykit island: cannot open the link');
        }
    }

    /** Traykit filters Discord itself: its own notifications stay out of the bubble. */
    _isFilteredDiscord(n) {
        if (!this._traykitProp('DiscordFilter'))
            return false;
        const name = `${n.source?.title ?? ''} ${n.source?.app?.get_id?.() ?? ''}`.toLowerCase();
        const ours = [...(this._messageSources?.values() ?? [])].includes(n.source);
        return name.includes('discord') && !ours;
    }

    _watchNotifications() {
        this._messageSources = new Map();
        const tray = Main.messageTray;
        this._sourceIds = new Map();
        const watch = source => {
            if (this._sourceIds.has(source))
                return;
            const changed = () => this._onNotificationsChanged();
            this._sourceIds.set(source, [
                source.connect('notification-added', changed),
                source.connect('notification-removed', changed),
                source.connect('notification-request-banner', (_s, n) => this._onBanner(n)),
            ]);
        };
        const unwatch = source => {
            this._sourceIds.get(source)?.forEach(id => source.disconnect(id));
            this._sourceIds.delete(source);
            this._onNotificationsChanged();
        };
        tray.getSources().forEach(watch);
        this._connect(tray, 'source-added', (_t, source) => watch(source));
        this._connect(tray, 'source-removed', (_t, source) => unwatch(source));
    }

    /** GNOME's banners are blocked while the island runs: it shows them instead. */
    _onBanner(n) {
        if (this._destroyed || n.acknowledged || n.urgency === MessageTray.Urgency.LOW)
            return;
        if (this._isFilteredDiscord(n))
            return;
        // Same rules as GNOME: the app's settings and Do Not Disturb.
        if (!n.source?.policy?.showBanners && n.urgency !== MessageTray.Urgency.CRITICAL)
            return;
        // The active mode decides (critical ones, like a battery about to die, always drop down).
        if (n.urgency !== MessageTray.Urgency.CRITICAL &&
            !this._modeAllows(n.source?.title, n.source?.app?.get_name?.(), n.source?.app?.get_id?.()?.replace(/\.desktop$/, '')))
            return;
        const title = n.title || n.source?.title || '';
        this._showBubble('dialog-information-symbolic', title, plain(n.body ?? '', n.useBodyMarkup), 'app', {
            gicon: n.gicon ?? n.source?.icon ?? null,
            onClick: () => n.activate(),
        });
    }

    _notifications() {
        const list = [];
        for (const source of Main.messageTray.getSources()) {
            for (const n of source.notifications) {
                if (!this._isFilteredDiscord(n))
                    list.push(n);
            }
        }
        const time = n => n.datetime?.to_unix() ?? 0;
        return list.sort((a, b) => time(b) - time(a));
    }

    _onNotificationsChanged() {
        if (this._destroyed)
            return;
        if (this.menu.isOpen)
            this._renderNotifications();
    }

    _renderNotifications() {
        if (this._destroyed)
            return;
        const all = this._notifications();
        this._notifs.destroy_all_children();
        this._notifs.visible = all.length > 0;
        if (!all.length)
            return;
        const head = new St.BoxLayout();
        head.add_child(new St.Label({text: 'Notifications', style_class: 'traykit-island-heading',
            x_expand: true, y_align: Clutter.ActorAlign.CENTER}));
        const clear = new St.Button({label: 'Clear', style_class: 'traykit-island-chip', can_focus: true});
        clear.connect('clicked', () => {
            for (const n of this._notifications()) {
                if (!n.resident)
                    n.destroy();
            }
        });
        head.add_child(clear);
        this._notifs.add_child(head);
        const shown = all.slice(0, NOTIFICATIONS_SHOWN);
        for (const n of shown) {
            n.acknowledged = true;
            this._notifs.add_child(this._notificationRow(n));
        }
        if (all.length > shown.length) {
            this._notifs.add_child(new St.Label({text: `${all.length - shown.length} more`,
                style_class: 'traykit-island-more'}));
        }
    }

    _notificationRow(n) {
        const row = new St.BoxLayout({style_class: 'traykit-island-notif', x_expand: true});
        const gicon = n.gicon ?? n.source?.icon;
        row.add_child(new St.Icon({gicon, icon_size: 24, style_class: 'traykit-island-notif-icon',
            y_align: Clutter.ActorAlign.START, fallback_icon_name: 'dialog-information-symbolic'}));
        const text = new St.BoxLayout({vertical: true, x_expand: true});
        const top = new St.BoxLayout();
        const title = new St.Label({text: n.title || n.source?.title || '',
            style_class: 'traykit-island-notif-title', x_expand: true});
        title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        top.add_child(title);
        top.add_child(new St.Label({text: ago(n.datetime), style_class: 'traykit-island-notif-time'}));
        text.add_child(top);
        const body = plain(n.body ?? '', n.useBodyMarkup);
        if (body) {
            const label = new St.Label({text: body, style_class: 'traykit-island-notif-body'});
            label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            label.clutter_text.line_wrap = true;
            label.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
            text.add_child(label);
        }
        row.add_child(text);

        const open = new St.Button({child: row, style_class: 'traykit-island-notif-button', x_expand: true,
            can_focus: true});
        open.connect('clicked', () => {
            this.menu.close();
            n.activate();
        });
        const close = new St.Button({style_class: 'traykit-island-round small', child: icon('window-close-symbolic', 12),
            can_focus: true, accessible_name: 'Dismiss', y_align: Clutter.ActorAlign.START});
        close.connect('clicked', () => n.destroy());
        const line = new St.BoxLayout({x_expand: true});
        line.add_child(open);
        line.add_child(close);
        return line;
    }

    _cleanup() {
        if (this._destroyed)
            return;
        this._destroyed = true;
        this._claudeMonitor?.cancel();
        this._claudeMonitor = null;
        if (this._bubble) {
            Main.layoutManager.removeChrome(this._bubble);
            this._bubble.destroy();
            this._bubble = null;
        }
        this._sourceIds?.forEach((ids, source) => ids.forEach(id => source.disconnect(id)));
        this._sourceIds = null;
        for (const id of this._sources)
            GLib.source_remove(id);
        this._sources.clear();
        for (const [obj, id] of this._signals) {
            try {
                obj.disconnect(id);
            } catch (e) {
                // already gone
            }
        }
        this._signals = [];
        this._sinkSignals?.forEach(id => this._sink?.disconnect(id));
        this._sourceSignals?.forEach(id => this._source?.disconnect(id));
        this._mpris?.destroy();
        this._mpris = null;
        this._soup?.abort();
    }
});

/** What extension.js drives: put the island in the top bar and take it out. */
export class Island {
    constructor(extension, modules) {
        this._ext = extension;
        this._modules = modules;
    }

    enable() {
        this._button = new IslandButton(this._ext, this._modules);
        const dateMenu = Main.panel.statusArea.dateMenu;
        const clock = dateMenu?.container;
        const parent = clock?.get_parent();
        if (parent) {
            this._clockParent = parent;
            this._clockIndex = parent.get_children().indexOf(clock);
            Main.panel.addToStatusArea(this._ext.uuid, this._button, Math.max(this._clockIndex, 0), 'center');
            parent.remove_child(clock);
            this._button.adoptClock(clock, dateMenu);
        } else {
            Main.panel.addToStatusArea(this._ext.uuid, this._button, 1, 'center');
        }
        // Super+V and the clock's shortcut open the island instead of GNOME's menu.
        // The volume keys: GNOME's popup carries the level, even when the mixer misses it.
        const osd = Main.osdWindowManager;
        this._showOsdWindow = osd._showOsdWindow;
        const island = this;
        osd._showOsdWindow = function (monitorIndex, icon, label, level, maxLevel) {
            const name = icon?.to_string?.() ?? '';
            if (name.includes('audio-volume') && typeof level === 'number')
                island._button?.onVolumeOsd(level, name.includes('muted'));
            return island._showOsdWindow.call(this, monitorIndex, icon, label, level, maxLevel);
        };
        this._toggleCalendar = Main.panel.toggleCalendar;
        Main.panel.toggleCalendar = () => this._button?.menu.toggle();

        // The island shows new notifications in its bubble: keep GNOME's banners
        // off. GNOME unblocks them whenever a menu in the middle of the bar
        // closes, so the property is pinned until the island is turned off.
        const tray = Main.messageTray;
        Object.defineProperty(tray, 'bannerBlocked', {
            configurable: true,
            get: () => true,
            set: () => {},
        });
        tray._bannerBlocked = true;
        tray._updateState?.();

        this._dbus = Gio.DBusExportedObject.wrapJSObject(ISLAND_XML, {
            Notify: (app, title, body, kind) => this._button?.postMessage(app, title, body, kind),
            Post: fields => {
                const get = key => String(fields[key]?.deepUnpack?.() ?? fields[key] ?? '');
                this._button?.postMessage(get('app'), get('title'), get('body'), get('kind'),
                    {icon: get('icon'), uri: get('uri'), sound: get('sound')});
            },
        });
        this._dbus.export(Gio.DBus.session, ISLAND_PATH);
        this._nameId = Gio.bus_own_name_on_connection(Gio.DBus.session, ISLAND_NAME,
            Gio.BusNameOwnerFlags.NONE, null, null);
    }

    disable() {
        if (this._nameId) {
            Gio.bus_unown_name(this._nameId);
            this._nameId = 0;
        }
        this._dbus?.unexport();
        this._dbus = null;
        if (Object.hasOwn(Main.messageTray, 'bannerBlocked')) {
            delete Main.messageTray.bannerBlocked;
            Main.messageTray.bannerBlocked = false;
        }
        if (this._showOsdWindow) {
            Main.osdWindowManager._showOsdWindow = this._showOsdWindow;
            this._showOsdWindow = null;
        }
        if (this._toggleCalendar) {
            Main.panel.toggleCalendar = this._toggleCalendar;
            this._toggleCalendar = null;
        }
        // The clock lives inside the pill: put it back first, or it would be
        // destroyed with the island.
        const clock = this._button?.releaseClock();
        if (clock && !clock.get_parent()) {
            const parent = this._clockParent ?? Main.panel._centerBox;
            const index = Math.min(this._clockIndex ?? 0, parent.get_n_children());
            parent.insert_child_at_index(clock, Math.max(index, 0));
        }
        this._clockParent = null;
        this._button?.destroy();
        this._button = null;
    }
}
