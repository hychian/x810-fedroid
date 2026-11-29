#!/usr/bin/python3
"""Minimal stand-in for the reference GNOME Shell overlay, for a live EL721 test.

Fullscreen black window with the sensor target.  It provides the two things
the EL721 libfprint driver waits for:
  /run/gts9u-fingerprint-ui/ready      "ready <expires_us>"  (rolling lease)
  /run/gts9u-fingerprint-ui/presented  "ready <token+1s>"    (after a frame
                                        is painted for a light request)
and shows the test status written by fp-test.py.  Escape quits.
"""
import os
import sys

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

UI_DIR = '/run/gts9u-fingerprint-ui'
LEASE = UI_DIR + '/ready'
PRESENTED = UI_DIR + '/presented'
ACTIVE = '/run/gts9u-fingerprint/active'
LIGHT = '/run/gts9u-fingerprint/light'
STATUS = '/run/gts9u-fingerprint/test-status'
FOD_STATE = '/sys/bus/i2c/devices/11-0049/fod_state'

# Sensor centre in FTS raw coordinates (portrait, X 0-1751, Y 0-2799): the
# driver's EL721_FOD_RECT "798 2582 953 2737" (stock DT etspi-position 13.30 mm).  The input driver maps
# ABS_X = raw Y, ABS_Y = 1751 - raw X onto the landscape-native 2800x1752 panel.
RAW_X, RAW_Y = 875.5, 2659.5
U_N = (RAW_Y + 0.5) / 2800.0
V_N = (1751.0 - RAW_X + 0.5) / 1752.0
SENSOR_NATIVE_PX = 160.0
# --sweep: each light request uses the next disc level (sRGB grey), to look for
# optical overexposure.  Relative luminance is roughly level ** 2.2.
SWEEP_LEVELS = (1.0, 0.8, 0.65, 0.5, 0.4, 0.3)
SWEEP = '--sweep' in sys.argv


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def write_atomic(path, text):
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        f.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def lease_value(contents, word):
    if not contents or not contents.startswith(word + ' '):
        return None
    try:
        return int(contents.split()[1])
    except (IndexError, ValueError):
        return None


def mutter_transform():
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        reply = bus.call_sync('org.gnome.Mutter.DisplayConfig',
                              '/org/gnome/Mutter/DisplayConfig',
                              'org.gnome.Mutter.DisplayConfig', 'GetCurrentState',
                              None, None, Gio.DBusCallFlags.NONE, 2000, None)
        for logical in reply.unpack()[2]:
            if any(spec[0] == 'DSI-1' for spec in logical[5]):
                return int(logical[3])
    except GLib.Error as error:
        print(f'transform query failed: {error.message}', flush=True)
    return 0


def sensor_point(transform, width, height):
    x, y = U_N, V_N
    points = [(x, y), (1 - y, x), (1 - x, 1 - y), (y, 1 - x),
              (1 - x, y), (y, x), (x, 1 - y), (1 - y, 1 - x)]
    u, v = points[transform if 0 <= transform <= 7 else 0]
    return u * width, v * height, SENSOR_NATIVE_PX * max(width, height) / 2800.0


class Overlay(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title='EL721 test')
        self.transform = mutter_transform()
        self.size = (0, 0)
        self.handled_token = 0
        self.after_paint_id = 0
        self.finish_at = 0
        self.level = 1.0
        self.sweep_index = 0
        print(f'Mutter transform for DSI-1: {self.transform}', flush=True)

        self.area = Gtk.DrawingArea()
        self.area.set_draw_func(self.draw)
        self.area.connect('resize', self.on_resize)
        self.set_child(self.area)

        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self.on_key)
        self.add_controller(keys)
        click = Gtk.GestureClick()
        click.set_touch_only(False)
        click.connect('pressed', self.on_press)
        self.area.add_controller(click)

        self.connect('close-request', self.on_close)
        self.fullscreen()
        GLib.timeout_add(200, self.tick_lease)
        GLib.timeout_add(5, self.tick_light)
        GLib.timeout_add(100, self.tick_redraw)

    # --- geometry / drawing -------------------------------------------------
    def on_resize(self, _area, width, height):
        if (width, height) != self.size:
            self.size = (width, height)
            self.transform = mutter_transform()
            cx, cy, d = sensor_point(self.transform, width, height)
            print(f'window {width}x{height} transform {self.transform}: '
                  f'target centre ({cx:.0f},{cy:.0f}) diameter {d:.0f}', flush=True)

    def driver_active(self):
        expires = lease_value(read(ACTIVE), 'active')
        return expires is not None and expires > GLib.get_monotonic_time()

    def draw(self, _area, cr, width, height):
        cr.set_source_rgb(0, 0, 0)
        cr.paint()
        cx, cy, d = sensor_point(self.transform, width, height)
        active = self.driver_active()
        if active:
            cr.set_source_rgb(self.level, self.level, self.level)
            cr.arc(cx, cy, d * 0.55, 0, 6.2832)
            cr.fill()
        else:
            cr.set_source_rgb(0.45, 0.45, 0.45)
            cr.set_line_width(3)
            cr.arc(cx, cy, d * 0.55, 0, 6.2832)
            cr.stroke()
        # Guide ring, well outside the lit disc.
        cr.set_source_rgb(0.25, 0.25, 0.25)
        cr.set_line_width(2)
        cr.arc(cx, cy, d * 0.95, 0, 6.2832)
        cr.stroke()

        text = (read(STATUS) or 'Esperando el script de prueba…').strip()
        if not active and not text.startswith('FIN'):
            text += '\n\n(círculo gris: el sensor no está esperando todavía)'
        layout = PangoCairo.create_layout(cr)
        layout.set_width(int((width - 60) * Pango.SCALE))
        layout.set_alignment(Pango.Alignment.CENTER)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_font_description(Pango.FontDescription.from_string('Sans 22'))
        layout.set_text(text, -1)
        _, logical = layout.get_pixel_extents()
        top = height * 0.12
        if top < cy < top + logical.height + 40:
            top = cy + d + 30
        cr.move_to(30, top)
        cr.set_source_rgb(0.92, 0.92, 0.92)
        PangoCairo.show_layout(cr, layout)

    # --- driver handshake ---------------------------------------------------
    def tick_lease(self):
        if os.access(UI_DIR, os.W_OK) and self.get_mapped():
            try:
                write_atomic(LEASE, f'ready {GLib.get_monotonic_time() + 1_500_000}\n')
            except OSError as error:
                print(f'lease write failed: {error}', flush=True)
        return GLib.SOURCE_CONTINUE

    def tick_light(self):
        token = lease_value(read(LIGHT), 'prepare')
        now = GLib.get_monotonic_time()
        if token and token != self.handled_token and 0 <= now - token < 900_000:
            self.handled_token = token
            if SWEEP:
                self.level = SWEEP_LEVELS[self.sweep_index % len(SWEEP_LEVELS)]
                self.sweep_index += 1
                print(f'{GLib.DateTime.new_now_local().format("%H:%M:%S.%f")[:12]} '
                      f'light {token}: sweep #{self.sweep_index} level {self.level}', flush=True)
            self.area.queue_draw()
            clock = self.area.get_frame_clock()
            if clock and not self.after_paint_id:
                self.after_paint_id = clock.connect('after-paint', self.on_after_paint, token)
            elif not clock:
                GLib.timeout_add(35, self.ack_light, token)
        return GLib.SOURCE_CONTINUE

    def on_after_paint(self, clock, token):
        clock.disconnect(self.after_paint_id)
        self.after_paint_id = 0
        # Same conservative gate as the reference overlay's fallback path.
        GLib.timeout_add(35, self.ack_light, token)

    def ack_light(self, token):
        if lease_value(read(LIGHT), 'prepare') != token:
            return GLib.SOURCE_REMOVE
        if GLib.get_monotonic_time() - token >= 1_000_000:
            print(f'light {token}: too late, not acknowledged', flush=True)
            return GLib.SOURCE_REMOVE
        try:
            write_atomic(PRESENTED, f'ready {token + 1_000_000}\n')
            print(f'light {token}: presented after '
                  f'{(GLib.get_monotonic_time() - token) / 1000:.0f} ms', flush=True)
        except OSError as error:
            print(f'presented write failed: {error}', flush=True)
        return GLib.SOURCE_REMOVE

    def tick_redraw(self):
        self.area.queue_draw()
        status = read(STATUS) or ''
        if status.startswith('FIN'):
            if not self.finish_at:
                self.finish_at = GLib.get_monotonic_time() + 8_000_000
            elif GLib.get_monotonic_time() > self.finish_at:
                self.close()
        return GLib.SOURCE_CONTINUE

    # --- input / exit -------------------------------------------------------
    def on_press(self, _gesture, _n, x, y):
        print(f'touch at window ({x:.0f},{y:.0f}); fod_state: '
              f'{(read(FOD_STATE) or "?").strip()}', flush=True)

    def on_key(self, _controller, keyval, _code, _state):
        if keyval == 0xff1b:  # Escape
            self.close()
            return True
        return False

    def on_close(self, *_):
        for path in (LEASE, PRESENTED):
            try:
                os.unlink(path)
            except OSError:
                pass
        return False


def main():
    app = Gtk.Application(application_id='org.x810.El721TestOverlay')
    app.connect('activate', lambda a: Overlay(a).present())
    return app.run([sys.argv[0]])


if __name__ == '__main__':
    sys.exit(main())
