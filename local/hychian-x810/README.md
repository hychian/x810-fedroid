# Estado local de la Tab S9+ (SM-X810), 2026-11-30

Instantánea de todo lo hecho en esta tablet, para poder recuperarlo después de
un reset. El código del port está en las ramas de este fork; aquí están la
configuración local de `/etc`, las herramientas de desarrollo y cómo
reconstruir lo que estaba flasheado.

## Ramas en GitHub (hychian/x810-fedroid)

| Rama | Contenido |
|---|---|
| `fix/usb-c-usb3-pps` | Arreglos de kernel listos para PR: puerto USB-C tras OTG (#34), USB 3 por PS5169 mode-switch (#35), cortes PPS (#36), no reintentar carga directa con cargadores sin PPS, botón de encendido = bloquear y apagar pantalla, GNOME sin suspensión por inactividad, documentación de sensores (#25a) |
| `local/hychian-setup` | Esta carpeta, por encima de la rama anterior |
| `feat/fts1ba90a-fod` | Trabajo del lector de huella bajo pantalla (FTS1BA90A / EL721) |
| `fix/nft-fib-inet` | `CONFIG_NFT_FIB_INET` para quitar el parche IPv6_rpfilter de firewalld |

## Lo que estaba flasheado

| Partición | Imagen | sha256 | Contenido |
|---|---|---|---|
| boot (sda21) | `boot-usb3.img` | `e9b52167…` | kernel 7.2.0 con PPS + USB-C + USB 3 |
| vendor_boot (sda24) | `vendor_boot-usb3.img` | `e471f4f2…` | ramdisk/cmdline originales + DTB con `mode-switch` |
| (sin flashear) | `boot-nopps.img` | `cf1a01c3…` | lo anterior + no reintentar PPS en cargadores fijos |

Copias en la microSD, carpeta `x810-fod-test/` (ver `LEEME.txt` allí).
Originales: `boot-ORIGINAL-respaldo.img`, `vendor_boot-ORIGINAL-respaldo.img`.

**Importante:** el ABL de Samsung arranca con el DTB de **vendor_boot**, no con
el que va pegado al kernel en boot. Cualquier cambio de DTS necesita
`dev-tools/make-vendor-boot.sh`.

## Reconstruir

Kernel (árbol `linux-7.2` con `kernel/files` y `kernel/patches` aplicados,
`.config` = `kernel/files/config-mainline.aarch64`):

```sh
export KBUILD_BUILD_USER=x810-reproducible KBUILD_BUILD_HOST=x810-reproducible \
       KBUILD_BUILD_TIMESTAMP='1970-01-01 00:00:00 UTC' KBUILD_BUILD_VERSION=1
make LLVM=1 HOSTCFLAGS="-include u128-fix.h" -j8 Image
gzip -9n -c arch/arm64/boot/Image > Image.gz
dev-tools/make-boot.sh Image.gz <dtb> boot.img          # boot
dev-tools/make-vendor-boot.sh <vendor_boot actual> <dtb> vendor_boot.img
```

El DTB es el del kernel compilado con `kernel/files/sm8550-samsung-gts9wifi.dts`
(o el actual con `fdtput -t bx <dtb> /soc@0/geniqup@8c0000/i2c@890000/redriver@28 mode-switch`).

Flasheo (hace copia, verifica y restaura sola si la relectura no coincide):

```sh
pkexec dev-tools/flash-part.sh boot        <img> <copia-del-actual>
pkexec dev-tools/flash-part.sh vendor_boot <img> <copia-del-actual>
```

Recuperación: OrangeFox → Install Image → imagen de la microSD → partición.

## Configuración local (`etc/`)

`pkexec sh local/hychian-x810/restore-local.sh [dir-sensores-stock]` la reaplica.
Para una reinstalación completa de Fedora, ver `REINSTALL.md`.

- `x810-power-profile-tuning.json`: perfil Performance con `cpu_boost=false`
  (qcom-cpufreq-hw no tiene boost; evita el flood "Cannot enable BOOST").
  Mantener CPU boost apagado en Tab Companion → Performance.
- `tuned/ppd.conf` + `tuned/profiles/x810-performance`: performance → governor
  `performance`.
- `x810-powerkey` override: pulsación corta = bloquear + apagar pantalla.
- `91-x810-no-idle-suspend` (dconf): GNOME no intenta suspender.
- Sensores: drop-in `BindReadOnlyPaths` que sirve los 35 configs stock EZI2 desde
  `/var/lib/x810-stock-sensors`. Solo hace falta mientras `/vendor` (en `super`)
  sea un build no stock (p. ej. Lineage 24) al que le falten configs.

## Fuera de git (a propósito)

- `fp-backup/` (efs, sec_efs, persist, persistent, keymaster, cabecera de super):
  **datos únicos y sensibles de esta tablet**, nunca a un repo público.
  Copia verificada en la microSD: `x810-fod-test/privado-NO-SUBIR/`.
- Configs de sensores stock de Samsung: microSD `x810-fod-test/sensores-stock-ezi2/`,
  o regenerarlos con `dev-tools/extract-stock-sensors.sh <AP_X810XXS6EZI2…zip>`.
- Imágenes boot/vendor_boot: microSD; reproducibles con lo de arriba.

## Pendiente

1. Flashear `boot-nopps.img` y probar USB 3 (SanDisk a 5000, ambas orientaciones),
   cargador, hub HDMI; abrir PR de `fix/usb-c-usb3-pps`.
2. Caja M.2 UGREEN: sin señal ni en USB 2 ni SS (funcionaba en One UI).
3. Medir cortes PPS con un cargador PPS y batería < 90 %.
4. Meter estos arreglos en el RPM / script de build (incluido vendor_boot).
5. Independizar el port del `/vendor` de `super`.
6. Suspensión (#28), cifrado de `/home`, copias de seguridad.
7. upower `online=2` (bug de upower), SanDisk 250 GB fsck/SMART.
