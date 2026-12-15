import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

const CMDDECK_BIN = '/usr/bin/cmddeck';
const DOUBLE_CLICK_MS = 260;

function launchCmddeck(args) {
    try {
        Gio.Subprocess.new(
            [CMDDECK_BIN, ...args],
            Gio.SubprocessFlags.NONE
        );
    } catch (err) {
        console.error(`[cmddeck@local] failed to launch ${CMDDECK_BIN}: ${err.message}`);
    }
}

const CmdDeckPanelButton = GObject.registerClass(
class CmdDeckPanelButton extends PanelMenu.Button {
    _init() {
        super._init(0.0, 'cmddeck', false);
        this._clickTimerId = 0;

        this._icon = new St.Icon({
            icon_name: 'utilities-terminal-symbolic',
            style_class: 'system-status-icon',
        });
        this.add_child(this._icon);

        this._buildContextMenu();
    }

    _buildContextMenu() {
        const quickItem = new PopupMenu.PopupMenuItem('Open Quick Deck (Saved)');
        quickItem.connect('activate', () => launchCmddeck(['--popup']));
        this.menu.addMenuItem(quickItem);

        const pinnedItem = new PopupMenu.PopupMenuItem('Open Pinned Above Windows');
        pinnedItem.connect('activate', () => launchCmddeck(['--popup', '--keep-above']));
        this.menu.addMenuItem(pinnedItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        const searchItem = new PopupMenu.PopupMenuItem('Search & Recipes');
        searchItem.connect('activate', () => launchCmddeck(['--explorer']));
        this.menu.addMenuItem(searchItem);

        const allItem = new PopupMenu.PopupMenuItem('All Commands Directory');
        allItem.connect('activate', () => launchCmddeck(['--all-commands']));
        this.menu.addMenuItem(allItem);
    }

    _clearClickTimer() {
        if (this._clickTimerId) {
            GLib.Source.remove(this._clickTimerId);
            this._clickTimerId = 0;
        }
    }

    vfunc_event(event) {
        const type = event.type();

        if (type === Clutter.EventType.BUTTON_PRESS) {
            const button = event.get_button();

            if (button === 3) {
                this.menu.toggle();
                return Clutter.EVENT_STOP;
            }

            if (button === 1) {
                if (this.menu.isOpen)
                    this.menu.close();

                if (this._clickTimerId) {
                    // Second click within DOUBLE_CLICK_MS -> open pinned above other windows
                    this._clearClickTimer();
                    launchCmddeck(['--popup', '--keep-above']);
                } else {
                    // Wait briefly to distinguish single-click from double-click
                    this._clickTimerId = GLib.timeout_add(
                        GLib.PRIORITY_DEFAULT,
                        DOUBLE_CLICK_MS,
                        () => {
                            this._clickTimerId = 0;
                            launchCmddeck(['--popup']);
                            return GLib.SOURCE_REMOVE;
                        }
                    );
                }
                return Clutter.EVENT_STOP;
            }
        } else if (type === Clutter.EventType.TOUCH_END) {
            launchCmddeck(['--popup']);
            return Clutter.EVENT_STOP;
        }

        return super.vfunc_event(event);
    }

    destroy() {
        this._clearClickTimer();
        super.destroy();
    }
});

export default class CmdDeckExtension extends Extension {
    enable() {
        this._button = new CmdDeckPanelButton();
        // Position 0 in 'right' places the icon directly next to the WiFi/Volume cluster.
        Main.panel.addToStatusArea(this.uuid, this._button, 0, 'right');
    }

    disable() {
        if (this._button) {
            this._button.destroy();
            this._button = null;
        }
    }
}
