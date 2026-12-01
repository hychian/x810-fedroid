# Reinstalar Fedora desde cero y volver a este estado

Orden pensado para un `linuxroot` vacío. Cada paso indica de dónde sale lo que
necesita: este repo (GitHub) o la microSD (`x810-fod-test/`).

## 0. Antes de empezar

- La microSD tiene que estar presente y entera. `privado-NO-SUBIR/` contiene:
  - `fp-backup/`: efs, sec_efs, persist, persistent, keymaster y cabecera de
    super. **No los flashees salvo para recuperar una partición dañada**; el
    instalador no los toca.
  - `home-hychian-20261201.tar.zst`: tu carpeta personal, sin cachés,
    `src/kbuild`, `ezi2`, el zip del firmware ni Ghidra.
  - `sistema-etc-20261201.tar.zst`: Wi-Fi guardadas, firewalld, tuned, drop-ins
    de systemd, `/usr/local`, sensores stock y los `/etc` modificados
    (lista en `sistema-etc-modificados.txt`).
  - Copia de las notas de memoria de Claude (`*.md`).
- Android con root y bootloader desbloqueado, como pide `INSTALL.md`.

## 1. Instalar el port base

Sigue `INSTALL.md` (`python3 tools/x810-install` desde un PC, o la ruta TWRP).
Usa el mismo usuario `hychian` para que el tar de `home` encaje.

## 2. Volver a las imágenes de arranque de esta rama

El instalador deja las imágenes de la release. Para tener los arreglos de hoy:

```sh
cd /run/media/$USER/*/x810-fod-test
pkexec <repo>/local/hychian-x810/dev-tools/flash-part.sh boot        boot-nopps-prueba.img      ~/boot-release.img
pkexec <repo>/local/hychian-x810/dev-tools/flash-part.sh vendor_boot vendor_boot-usb3-prueba.img ~/vendor_boot-release.img
```

Ojo: `vendor_boot-usb3-prueba.img` se construyó sobre el ramdisk y la cmdline
de la release del 2026-11-30. Si la release nueva cambia el initramfs, genera
uno nuevo con `dev-tools/make-vendor-boot.sh <vendor_boot de la release> <dtb con mode-switch> out.img`.
El kernel de `boot` debe coincidir con los módulos instalados (7.2.0-gts9wifi).

Si una release posterior ya incluye `fix/usb-c-usb3-pps`, sáltate este paso.

## 3. Paquetes que instalé encima del port

```sh
sudo dnf upgrade --refresh
sudo dnf install gh git meson gcc gcc-c++ cmake patch python3 glib2-devel \
  libgusb-devel libgudev-devel nss-devel pixman-devel openssl-devel \
  systemd-devel gobject-introspection-devel binutils python3-gobject \
  python3-cairo umockdev pkgconf-pkg-config flex bison bc \
  elfutils-libelf-devel perl dwarves make xz clang lld llvm openssl \
  nodejs24 nodejs24-bin nodejs24-npm nodejs24-npm-bin java-25-openjdk-devel \
  lz4 android-tools erofs-utils
flatpak install flathub com.visualstudio.code org.localsend.localsend_app
```

Tab Companion: instala su RPM (`tab-companion-*.noarch.rpm`, está en
`~/Downloads/tab-companion/` dentro del tar de home). Extensiones GNOME activas:
`gnome-gts9wifi@tabs9linux`, `dualboot@agcarbajo.github.io`,
`tab-companion-haptics@agcarbajo`.

## 4. Restaurar home y sistema

```sh
cd ~ && tar --zstd -xf /run/media/$USER/*/x810-fod-test/privado-NO-SUBIR/home-hychian-20261201.tar.zst
# Sistema: extrae solo lo que quieras, no todo /etc a ciegas
mkdir /tmp/etc-old && tar --zstd -xf .../sistema-etc-20261201.tar.zst -C /tmp/etc-old
sudo cp -a /tmp/etc-old/etc/NetworkManager/system-connections/* /etc/NetworkManager/system-connections/
sudo nmcli connection reload
```

Luego la configuración local de este repo:

```sh
pkexec sh local/hychian-x810/restore-local.sh \
  /run/media/$USER/*/x810-fod-test/sensores-stock-ezi2/sensors
```

(El argumento de sensores solo hace falta si `/vendor` en `super` no es el
stock EZI2.)

## 5. Entorno de desarrollo

- Árbol del kernel: descarga linux 7.2.0, aplica `kernel/patches` y copia
  `kernel/files` (ver `kernel/prepare.sh`), `.config` =
  `kernel/files/config-mainline.aarch64`. Compilación: ver `README.md`.
- REA + Ghidra (MCP de Claude Code): `npm` con prefijo `~/.local`
  (`~/.npmrc`), `npm i -g rea-agents`; Ghidra 12.2 en `~/.local/opt` y compilar
  sus nativos ARM64 con `support/gradle/gradlew --no-daemon buildNatives`;
  después `rea setup --client claude_code` con `GHIDRA_INSTALL_DIR` exportado.
- GitHub: el tar de home incluye `~/.config/gh/hosts.yml` (token de `gh`) y
  `~/.claude*` (sesión de Claude Code). Por eso ese tar es privado: si pierdes
  la microSD, revoca el token en GitHub y cierra la sesión de Claude.
  Alternativa limpia: `gh auth login` de nuevo.

## 6. Comprobar

- `systemctl --failed` vacío; `journalctl -b -g BOOST` sin errores.
- Sensores: `monitor-sensor --accel` da orientación; rotación de GNOME desbloqueada.
- USB 3: `dmesg | grep SuperSpeed` al conectar el SanDisk.
- Botón de encendido corto: bloquea y apaga pantalla.
