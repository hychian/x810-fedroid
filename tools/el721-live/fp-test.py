#!/usr/bin/python3
"""Live EL721 test with the built libfprint: probe/open, enroll, verify x2.

Run as root through fp-test.sh (sets LD_LIBRARY_PATH/GI_TYPELIB_PATH to the
EL721 build).  Status lines go to stdout and to /run/gts9u-fingerprint/
test-status, which fp-ui.py shows on screen.  A line starting with FIN ends
the overlay.
"""
import os
import sys
import time

import gi
gi.require_version('FPrint', '2.0')
from gi.repository import FPrint, Gio, GLib  # noqa: E402

STATUS = '/run/gts9u-fingerprint/test-status'
UI_LEASE = '/run/gts9u-fingerprint-ui/ready'
PRINT_PATH = '/var/lib/x810-fingerprint/test-print-right-index.fpr'
FINGER = FPrint.Finger.RIGHT_INDEX
FOD_BRIGHTNESS = '/sys/class/backlight/ae94000.dsi.0/fod_brightness'


def bright_levels():
    """--bright-sweep 1623,1800,2047: panel FOD WRDISBV per capture (cycled)."""
    if '--bright-sweep' not in sys.argv:
        return []
    return [int(v) for v in sys.argv[sys.argv.index('--bright-sweep') + 1].split(',')]


def set_fod_brightness(value):
    with open(FOD_BRIGHTNESS, 'w') as f:
        f.write(f'{value}\n')
    with open(FOD_BRIGHTNESS) as f:
        print(f'fod_brightness now {f.read().strip()}', flush=True)


def status(message):
    print(time.strftime('%H:%M:%S'), message.replace('\n', ' | '), flush=True)
    tmp = STATUS + '.tmp'
    with open(tmp, 'w') as f:
        f.write(message + '\n')
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATUS)


def ui_ready():
    try:
        with open(UI_LEASE) as f:
            word, value = f.read().split()
        return word == 'ready' and int(value) > GLib.get_monotonic_time()
    except (OSError, ValueError):
        return False


def is_retry(error):
    return 'retry' in GLib.quark_to_string(error.domain) if isinstance(error.domain, int) \
        else 'retry' in str(error.domain)


def verify_once(dev, enrolled, prompt):
    for attempt in range(1, 6):
        status(f'{prompt}\n(intento {attempt})')
        try:
            result = dev.verify_sync(enrolled, None, None, None)
        except GLib.Error as error:
            if is_retry(error):
                status(f'Reintenta: {error.message}')
                time.sleep(1.5)
                continue
            raise
        print(f'verify_sync returned {result!r}', flush=True)
        values = list(result) if isinstance(result, tuple) else [result]
        bools = [v for v in values if isinstance(v, bool)]
        return bools[-1] if bools else None
    return None


def main():
    status('Paso 1: buscando el sensor…')
    ctx = FPrint.Context()
    devices = ctx.get_devices()
    for d in devices:
        print(f'device: driver={d.get_driver()} id={d.get_device_id()} '
              f'name={d.get_name()!r} scan={d.get_scan_type().value_nick} '
              f'stages={d.get_nr_enroll_stages()} features={d.get_features()}',
              flush=True)
    found = [d for d in devices if d.get_driver() == 'el721']
    if not found:
        status('FIN: libfprint no encontró el EL721 (probe falló)')
        return 2
    dev = found[0]

    status('Paso 1: abriendo el sensor (carga de TAs en QTEE)…')
    started = time.monotonic()
    dev.open_sync(None)
    print(f'open_sync OK in {time.monotonic() - started:.1f} s', flush=True)
    status('Paso 1 OK: sensor detectado y abierto.')
    time.sleep(2)

    status('Esperando la ventana del círculo…')
    deadline = time.monotonic() + 180
    while not ui_ready():
        if time.monotonic() > deadline:
            status('FIN: la ventana del círculo no apareció')
            dev.close_sync(None)
            return 3
        time.sleep(0.2)

    stages = dev.get_nr_enroll_stages()
    template = FPrint.Print.new(dev)
    template.set_finger(FINGER)
    template.set_username('x810-test')
    template.set_description('X810 live test')

    max_tries = 18 if '--sweep' in sys.argv else 0
    if '--tries' in sys.argv:
        max_tries = int(sys.argv[sys.argv.index('--tries') + 1])
    cancellable = Gio.Cancellable()
    tries = [0]

    levels = bright_levels()
    level_index = [0]
    if levels:
        set_fod_brightness(levels[0])

    def progress(_device, completed, _print, _data, error):
        if levels:
            level_index[0] += 1
            set_fod_brightness(levels[level_index[0] % len(levels)])
        if error:
            tries[0] += 1
            if max_tries and tries[0] >= max_tries:
                status(f'Barrido terminado ({tries[0]} toques).')
                cancellable.cancel()
                return
            status(f'Inscripción {completed}/{stages}: repite\n({error.message})')
        else:
            status(f'Inscripción {completed}/{stages}\nLevanta el dedo y vuelve a apoyarlo')

    if max_tries:
        status(f'Diagnóstico: toca el círculo {max_tries} veces\n'
               'con el índice derecho; mantén el dedo apoyado\n'
               'hasta que cambie el texto, luego levántalo')
    else:
        status(f'Paso 2: inscripción del ÍNDICE DERECHO ({stages} toques)\n'
               'Apoya el dedo en el círculo y levántalo cuando cambie el número')
    enrolled = dev.enroll_sync(template, cancellable, progress, None)
    print(f'enrolled: finger={enrolled.get_finger().value_nick} '
          f'desc={enrolled.get_description()!r}', flush=True)
    data = enrolled.serialize()
    if isinstance(data, tuple):
        data = data[-1]
    os.makedirs(os.path.dirname(PRINT_PATH), mode=0o700, exist_ok=True)
    fd = os.open(PRINT_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(bytes(data))
    print(f'print saved: {PRINT_PATH} ({len(data)} bytes)', flush=True)
    status('Inscripción completa.')
    time.sleep(2)

    same = verify_once(dev, enrolled,
                       'Paso 3a: apoya el MISMO dedo (índice derecho)')
    status(f'Paso 3a: {"COINCIDE ✔" if same else "NO coincide ✘" if same is False else "sin resultado"}')
    time.sleep(3)
    other = verify_once(dev, enrolled,
                        'Paso 3b: ahora apoya OTRO dedo\n(por ejemplo el pulgar)')
    status(f'Paso 3b: {"NO coincide ✔ (correcto)" if other is False else "COINCIDE ✘ (falso positivo)" if other else "sin resultado"}')
    time.sleep(3)

    dev.close_sync(None)
    status(f'FIN: inscripción OK; mismo dedo={same}; otro dedo={other}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except GLib.Error as error:
        status(f'FIN: error: {error.message} ({error.domain}:{error.code})')
        sys.exit(1)
    except Exception as error:  # noqa: BLE001
        status(f'FIN: error: {error!r}')
        raise
    finally:
        if bright_levels():
            try:
                set_fod_brightness(1623)
            except OSError as error:
                print(f'could not restore fod_brightness: {error}', flush=True)
