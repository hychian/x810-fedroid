# Estado local de la Tab S9+ (SM-X810), 2026-12-02

Esta carpeta guarda cómo está esta tablet y cómo recuperarla después de un
reset. El código del port vive en las ramas del fork; aquí están la
configuración local, las herramientas y las instrucciones. Para reinstalar
desde cero, ve directamente a `REINSTALL.md`.

## Resumen

Es una versión estable de fedroid, hecha sobre upstream más seis arreglos
propios (todos enviados como PR):

| PR upstream | Arreglo | Verificado en la tablet |
|---|---|---|
| [#2](https://github.com/iamSlightlyWind/x810-fedroid/pull/2) | `CONFIG_NFT_FIB_INET`: firewalld arranca con `IPv6_rpfilter=strict` | firewalld activo, regla rpfilter cargada |
| [#3](https://github.com/iamSlightlyWind/x810-fedroid/pull/3) | USB-C tras OTG, USB 3 (PS5169 mode-switch), cortes de carga PPS | PPS: 4,57 A de media (antes 3,3 A), 88 % del tiempo cargando |
| [#4](https://github.com/iamSlightlyWind/x810-fedroid/pull/4) | Cuelgue de suspensión: `dw9808` (enfoque de cámara) hacía I2C al suspender | 35+ ciclos `deep`/`s2idle` sin fallos |
| [#5](https://github.com/iamSlightlyWind/x810-fedroid/pull/5) | Doble toque desde `deep`: alimentaciones táctiles también en el voto de reposo de RPMh | despierta tras 19 min en `deep` |
| [#6](https://github.com/iamSlightlyWind/x810-fedroid/pull/6) | Los sensores volvían a morir tras cada despertar (hook de suspensión rechazado por systemd) | acelerómetro vuelve tras `systemctl suspend` |

Consumo en suspensión, medido una noche en `deep` con el doble toque activo:
**0,67 %/h** (unos 6 días con la batería llena).

## Ramas en GitHub (hychian/x810-fedroid)

| Rama | Contenido |
|---|---|
| `main` | = `stable/2026-12-01` (sin el commit del #6). El CI del port compila y publica las releases desde aquí |
| `stable/2026-12-01` | upstream + #2, #3, #4, #5 y #6. Receta del kernel instalado |
| `local/hychian-setup` | esta carpeta (kit de restauración y herramientas) |
| `fix/…`, `pr/usb-c-usb3-pps` | ramas de los PR |
| `backup/main-20261202` | `main` anterior del fork, con 6 commits sin probar: GENI I2C del pogo, `auto_brightness`, handover del ADSP, QTEE/libfprint, UFS opcional |
| `feat/fts1ba90a-fod` | trabajo del lector de huella (EL721), sin terminar |

## Lo que está instalado

| Partición | Imagen | sha256 al flashear | Copia en la microSD |
|---|---|---|---|
| boot | `~/src/fod-test/dtw/boot-dtw.img` | `66378b50…` | `boot-ESTABLE-20261201b.img` |
| vendor_boot | `~/src/fod-test/dtw/vendor_boot-dtw.img` | `dfd47175…` | `vendor_boot-ESTABLE-20261201b.img` |

- El kernel se compiló desde un árbol limpio (`~/src/kbuild/clean/linux-7.2`):
  rama estable más el parche IPCC experimental (`X810_SUSPEND_EXPERIMENTAL=1`).
  Imagen del kernel descomprimida: `2e541aef…`.
- `gts9wifi-mem-reclaim` recorta el DTB de las dos particiones en cada arranque
  (unos 710 MiB de RAM). **Por eso el hash de las particiones cambia tras el
  primer arranque. Es normal.**
- El ABL de Samsung usa el DTB de **vendor_boot**, no el pegado a boot.
  Cualquier cambio de DTS necesita `dev-tools/make-vendor-boot.sh`.
- `~/src/kbuild/linux-7.2` es el árbol de los experimentos (FOD, `last_kmsg`…).
  Funciona y se conserva a propósito.

## Configuración local

`pkexec sh local/hychian-x810/restore-local.sh` la reaplica entera:

- **Suspensión** (`dev-tools/enable-suspend.sh`, con `undo` para revertirla):
  - quita la máscara de `suspend.target` y `sleep.target`;
  - cerrar la funda suspende;
  - `MemorySleepMode=deep`;
  - GNOME suspende tras 15 min sin uso.
- **Sensores tras despertar**: `gts9wifi-sensors-after-resume.service` (PR #6).
- **Botón de encendido**: `x810-powerkey` (versión del PR #3). Pulsación corta =
  suspender; si la suspensión estuviera enmascarada, bloquea y apaga la pantalla.
- **firewalld**: `IPv6_rpfilter=strict`. El módulo `modules/nft_fib_inet.ko`, sin
  firmar y compilado para la versión estable, va en `/lib/modules/…/updates`.
- **Perfil Performance sin CPU boost** (`x810-power-profile-tuning.json`,
  `tuned`). Evita el mensaje repetido "Cannot enable BOOST".
- **Waydroid**: drop-in que conserva los `/dev/binder*` reales y oculta el
  `/vendor` del host.
- **Doble toque y carga rápida activados**, con el helper del port
  (`/usr/libexec/gts9wifi-device-control set double-tap-to-wake|fast-charge 0|1`).
  Interfaz: icono "Controles de la tablet" (ajustes de la extensión
  `gnome-gts9wifi`).
- **Vigilante de arranque** (`bootset-guard/`): en cada arranque comprueba que
  boot y vendor_boot son una versión aprobada.
  - Si lo son, actualiza la copia que Tab Companion restaura al volver de
    Android. Esa copia se había quedado vieja y devolvió el kernel antiguo
    el 2026-12-01.
  - Si no lo son, avisa al iniciar sesión.
  - `pkexec /usr/local/libexec/x810-bootset-guard status|approve`.
- **Sensores stock** (opcional, con argumento): solo hace falta si `/vendor` en
  `super` es un build no stock al que le faltan configs.

## Herramientas (`dev-tools/`)

| Script | Para qué |
|---|---|
| `flash-part.sh boot\|vendor_boot <img> <copia>` | Flashear con copia previa y verificación (restaura sola si falla la relectura) |
| `make-boot.sh`, `make-vendor-boot.sh`, `vb_unpack.py` | Generar boot y vendor_boot (`EXTRA_CMDLINE=` añade parámetros) |
| `suspend-test.sh <s2idle\|deep> [s-rtc] [ciclos]` | Ciclos de suspensión con log por ciclo. Variables: `PM_TEST=`, `PM_ASYNC=0`, `PRINT_TIMES=1`, `CONSOLE_SUSPEND=N`, `UNBIND=`, `SDLOG=` |
| `noche.sh antes\|despues` | Consumo nocturno: %/h, horas dormida, qué la despertó |
| `enable-suspend.sh [undo]` | Activar o desactivar la suspensión en el uso diario |
| `pps-trace.sh` | ftrace del SM5440 más muestras de corriente |

Ojo: `suspend-test.sh` suspende escribiendo directamente en `/sys/power/state`,
**sin pasar por systemd**, así que no ejecuta los hooks de suspensión. Para
probar el camino real, usa `systemctl suspend`.

## Lecciones aprendidas

- **Cuelgues de suspensión.** Se aislaron con `pm_test` por niveles: freezer
  OK, devices cuelga, y luego desvincular dispositivos por grupos hasta dar
  con `dw9808`. `last_kmsg` y ramoops **no sirven** en esta tablet:
  - el bootloader reconstruye la región `sec-log`;
  - ramoops en `sec-pmsg` causó un bootloop.
- **Doble toque.** Funcionaba en `s2idle` solo durante los primeros segundos.
  Limitar el reposo de la CPU a WFI lo arreglaba, y eso apuntó al voto de
  reposo de RPMh.
- **`power/wakeup` del táctil.** Tiene que estar en `disabled` si el doble
  toque está apagado. Si no, el núcleo de I2C arma la IRQ y aborta cada
  suspensión.

## Fuera de git (a propósito)

- `fp-backup/` (efs, sec_efs, persist, persistent, keymaster, cabecera de
  super): **datos únicos y sensibles**. Están en la microSD,
  `x810-fod-test/privado-NO-SUBIR/`.
- Configs de sensores stock: en la microSD, `x810-fod-test/sensores-stock-ezi2/`.

## Pendiente

1. **Build del CI en el fork** (run 46886597852, rama `main` sin IPCC ni #6).
   Cuando termine:
   - instalar los RPMs y las imágenes;
   - quitar `updates/nft_fib_inet.ko`;
   - `x810-bootset-guard approve`;
   - probar 10 `deep`, 10 `s2idle`, doble toque y una noche.

   Si pasa, el parche IPCC sobra. Después, poner `main` igual a
   `stable/2026-12-01` (con el #6) para la siguiente release.
2. USB 3 con el SanDisk en las dos orientaciones (última prueba del PR #3).
3. Upstream: esperar revisión de los PR #2 a #6. Los PR #2 y #3 usan los dos
   el número #34 en Known-Issues; habrá que renumerar el segundo que se fusione.
4. Mejora opcional: quitar el corte de ~0,3 s en cada renovación PPS
   (renegociar sin aparcar la bomba).
5. Validar o descartar los 6 commits de `backup/main-20261202`.
6. Grandes: huella EL721, independizar `/vendor` de `super`, caja M.2 UGREEN
   (hub con alimentación), cifrado de `/home`, copias de seguridad, upower
   `online=2`, SanDisk 250 GB fsck/SMART.
