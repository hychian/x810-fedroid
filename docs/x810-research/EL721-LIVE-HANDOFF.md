# EL721 (huella bajo pantalla) en X810: estado y traspaso

Estado al **2026-11-28 ~23:00** (hora de la tableta, -0400). Documento de traspaso
para continuar el proyecto desde otra PC (con o sin Claude Code). Complementa
`FOD-TOUCH-BRIDGE.md` y deja obsoleto `FINGERPRINT-LIVE-STATUS.md` (que todavía
describe la etapa solo-offline).

## 1. Resumen en 30 segundos

- Equipo: Galaxy Tab S9+ Wi-Fi **SM-X810** con este port (Fedora 44, kernel
  `7.2.0-gts9wifi`), arranque dual con Android. Recovery: **OrangeFox**.
- Objetivo: lector óptico **Egis EL721** bajo el panel (FOD) funcionando con
  libfprint/fprintd en Fedora.
- **Funciona en vivo:** arranque de SPSS (secure processor), `SECURE_READY` del
  owner, probe/open de libfprint, puente de toque FOD (FTS1BA90A), HBM del
  panel, handshake de luz con la UI.
- **Falla:** *todas* las capturas (≈90 en total) devuelven
  `result=39 coverage=0` con flag `0x80000000` = **INSUFFICIENT** (imagen sin
  crestas). Nunca se llega a la etapa 87 (TSP). No hay huella guardada.
- El lector funcionaba en One UI, sin protector de pantalla → es un problema
  de software.
- **Siguiente paso recomendado:** obtener el kernel open source de Samsung para
  **SM-X810** y comparar la secuencia FOD/HBM del panel rev-E (ver §6).

## 2. Arquitectura (qué pieza hace qué)

| Capa | Pieza | Dónde |
|---|---|---|
| Kernel | Puente FOD del touch FTS1BA90A (`fod_rect`, `fod_enable`, `fod_state`, `fod_property` en `11-0049`) | `kernel/files/fts1ba90a.c` (rama `feat/fts1ba90a-fod`) |
| Kernel | Panel ANA38407: `fod_mode`, `fod_ready`, `fod_circle`, **`fod_brightness`** (nuevo, 1..2047, def. 1623) | `kernel/files/panel-samsung-ana38407.c` |
| Kernel | `egis_el721` (companion, alimentación), `qcom_spss`, `spss_utils`, `tee` | `kernel/files/egis_el721.c`, config |
| Root, userspace | Supervisor de arranque seguro (solo una vez por arranque; nunca reinicia un SPU inicializado) | `tools/el721-live/x810-fingerprint-secure` → `/usr/libexec/` |
| Root, userspace | Aprovisionamiento desde las particiones propias de la tableta | `tools/el721-live/x810-fingerprint-provision` → `/var/lib/ubuntu-gts9u/fingerprint` |
| Root, userspace | Owner seguro (DMA bind, comandos 0x200/0x207/0x215/0x3121/0x2116) | `tools/el721-live/el721-secure-owner.c` (binario en `work/fp-owner`) |
| Root, userspace | Daemons Android `sec_nvm`, `spdaemon` + shims (`work/fp-shim/*.so`) | runtime aprovisionado |
| libfprint | Driver `el721` (QTEE, TA de Egis) | `specs/libfprint-el721/` + parches 0001-0004 |
| UI | Sustituto del overlay de GNOME Shell (lease `ready`, ack `presented`, disco blanco) | `tools/el721-live/fp-ui.py` |
| Test | Script de prueba root + GI | `tools/el721-live/fp-test.sh`, `fp-test.py` |

Detalles importantes:
- La NVM de los daemons SPU es **local de Fedora** (`/var/lib/x810-fingerprint/nvm`)
  montada con bind sobre `/mnt/vendor/persist` y `/mnt/vendor/spunvm` dentro de
  un *mount namespace privado*. **Nunca** dejar que escriban el persist real.
- Firmware SPSS copiado de `/vendor/firmware_mnt/image/spss1p.*` a
  `/usr/lib/firmware/` (`fp-stage-spss.sh`). Sin eso: `request_firmware -2`.
- Calibración propia desde `sec_efs` (`biometrics/meta/egis_calibration_data.bin`
  + `cell_id`, coincide con el panel). **No existe `egoptbds.dat`** → el parche
  0004 vacía el blob como hace One UI tras un reset (y el HAL hace
  `deleteBDS` + `load_bds` vacío antes de la primera inscripción, así que no es
  la causa).
- Modelo del lector en DT y driver: `X816`. Rect FOD actual del driver:
  `798 2582 953 2737` (centro raw ≈ (876,2660), de `etspi-position 13.30,0.00,9.10`
  del DTBO stock `/var/lib/x810-boot-sets/android/dtbo.img`). El círculo del
  DDIC (`fod_circle`) **no** está posicionado: no usarlo como referencia.

## 3. Cronología de pruebas en vivo (2026-11-28)

| Hora | Prueba | Resultado |
|---|---|---|
| ~21:00 | Flash kernel con puente FOD (`boot-fod-test.img`, sha `9697a287…`) | OK |
| 21:12 | Test de estado FOD (rect 744 2446 1044 2746), ~26 pares press/release | **PASA** (salto de secuencia +3 por par, polling 50 ms) |
| ~22:00 | Intento 1 de arranque seguro | Falla: faltaba `spss1p.mdt` en `/usr/lib/firmware` |
| 22:15 | Intento 2 | **PASA**: PBL_DONE, SW_INIT_DONE, "SP Apps were loaded", `SECURE_READY` (0x3121 → status -40, no fatal) |
| 22:22 | Probe + enroll (autorizado por el usuario), ~26 capturas, centro (880,2590) | Todas 39 / coverage 0 |
| 22:29 | Barrido de gris del disco (100 %→7 % luminancia), 14 capturas | Todas 39 → no es sobreexposición |
| 22:35 | Posición corregida al DT stock (876,2660), 25 capturas | Todas 39 → la posición estaba mal pero no era la única causa |
| 22:35 | `EL721_TA_TEXT=1` (buscar texto en respuestas del TA) | El TA no devuelve texto |
| 22:52 | Flash `boot-fodbright.img` (sha `dc63b808…`): `fod_brightness` escribible | Arranca OK |
| 22:53 | Barrido WRDISBV 1623 / 1850 / 2047 ×4 | Todas 39 → no es subexposición (en ese rango) |
| 22:56 | Barrido de espera post-HBM 100/300/600/1000 ms a 2047 ×3 | Todas 39 → no es el tiempo de rampa |

Patrón constante: `steps=4:0:0x80000000,5:0:0x80000000,0:39:0x80000000`
(en la primerísima captura de una sesión, los pasos 4 y 5 traen flag 0).
Tiempo de captura ≈ 700 ms.

### Decodificación del flag (HAL `libsfp_sensor.so`)

`android::finger_image_quality_map` (.data `0x8a660`, pares {máscara, código}
que recorre `check_image_quality`):

| Máscara | Código adquirido |
|---|---|
| `0x08000000` | 1 PARTIAL |
| `0x04000000` | 1003 (vendor) |
| `0x01000000` | 1001 (vendor) |
| `0x00002000` | 3 IMAGER_DIRTY |
| `0x00000100` | 4 TOO_SLOW |
| `0x00000008` | 1002 (vendor) |
| `0x00000002` | 5 TOO_FAST |
| `0x02000000` | 1006 (vendor) |
| `0x00000004` | 10012 (vendor) |
| **`0x80000000`** | **2 INSUFFICIENT** |

Notas de RE del HAL: las etiquetas PLT de `objdump` en `sfp.dis` están **mal**;
resolver con `readelf -r` (JUMP_SLOT). `update_bds` (PLT 0x84c18) solo desde
`fpSessionClose`; `load_bds` (PLT 0x84bd0) desde `common_prepare`, `pre_enroll`
("persbds"), `removeEnrolledTemplate`; sube con op 81 en trozos de 0x2a3000;
`update_bds` lee con op 82. `BAuthService::getRBinfo` lee
`/sys/class/fingerprint/fingerprint/rb` → DT stock `etspi-rb "585,-1,-1,FFFFFF"`
(nivel de brillo FOD 585 + blanco). El X910 usaba 385 (→ WRDISBV 1623,
fijo en nuestro driver de panel).

## 4. Descartado

1. Posición del sensor (corregida al DT stock).
2. Sobreexposición (barrido de gris del disco).
3. Subexposición dentro de WRDISBV 1623–2047.
4. Tiempo de estabilización del HBM (100–1000 ms).
5. Falta de `egoptbds.dat` (el HAL parte de BDS vacío igual).
6. Protector de pantalla / hardware (funcionaba en One UI).

## 5. Hipótesis restantes (en orden)

1. **Secuencia FOD/HBM del panel**: es la del X910 **rev-D** (`0x53 0xE0`,
   `0x51 <WRDISBV>`, `0xB0 0x0A 0xE0`, `0xE0 3C FD FF 15 00 00 66 CC 00 FF 12`
   = FOD óptico + FlatZ). El panel X810 es **rev-E** (`AMSA24VU05`, panel id
   `80 00 05`, cell id `c7130b380e1e300bf10c81`). Que cambiar WRDISBV no cambie
   nada encaja con una secuencia que no hace lo que creemos. También falta saber
   cómo mapea el nivel de plataforma **585** a luminancia en rev-E.
2. **Configuración del lado sensor** (exposición/integración/calibración) dentro
   del TA. Sondeo posible: el *sensor test* de fábrica del HAL
   (`getSensorTestResult`, `print_cbge_dump` en `libsfp_sensor.so`) por el TA.
3. Algo en el orden UI → HBM → captura que el TA espera (máscara/"compensation
   frame") distinto en X810.

## 6. Próximos pasos

### A. (Recomendado, se puede hacer en la PC) Kernel Samsung SM-X810

1. Descargar de <https://opensource.samsung.com> el paquete *SM-X810* (kernel,
   la versión más cercana al firmware que tenía la tableta). Requiere aceptar
   términos manualmente. Alternativa: buscar un mirror en GitHub.
2. Buscar los datos del panel: `grep -rIl -i 'ana38407\|AMSA24VU05\|gts9'` en
   `drivers/gpu/drm/msm/samsung/` (o `techpack/display/.../samsung/`). Ver los
   archivos `ss_dsi_panel_*` y los `.dtsi` del panel.
3. Buscar la secuencia FOD/máscara: `mask`, `finger_mask`, `FOD`, `hbm`,
   `mask_bl_level`, `0x53`, `B0 0A E0`, `samsung,fingerprint`, y la tabla
   candela/brillo que convierte el nivel de plataforma (585) a `0x51`.
4. Comparar con `ana38407_write_fod_locked()` en
   `kernel/files/panel-samsung-ana38407.c`; si difiere, adaptar para rev-E
   (por `panel id`/revisión) y generar nueva imagen de boot (§8).

### B. Sensor test de fábrica vía TA (offline primero)

RE en `libsfp_sensor.so` (en el bundle privado, `fp-hal/`) de
`getSensorTestResult` / `print_cbge_dump` para obtener id de comando y payload;
luego probarlo en vivo con el owner ya `SECURE_READY`.

## 7. Cómo repetir una sesión en vivo (en la tableta)

Reglas: `sudo` no funciona desde Claude Code → usar **`pkexec`** (diálogo de
GNOME). **Nunca** hacer `EVIOCGRAB` del touchscreen antes del diálogo de
contraseña (se usa el teclado en pantalla; la sesión se congeló una vez).
**Un solo arranque seguro por boot**; si falla, reiniciar.

Los scripts tienen rutas absolutas a `/home/hychian/src/x810-fedroid/work/...`;
en la tableta viven en `work/` (ignorado por git) y su copia versionada está en
`tools/el721-live/`.

```sh
# 0) una vez por instalación: copiar firmware SPSS y aprovisionar
pkexec work/fp-provision/fp-stage-spss.sh
pkexec work/fp-provision/fp-provision.sh
# 1) tras cada reinicio (una vez)
pkexec work/fp-provision/fp-secure-start.sh        # espera "SECURE_READY"
# 2) prueba (lanzar la UI después de autenticar pkexec)
pkexec work/fp-test/fp-test.sh --tries 12 [--bright-sweep 1623,1850,2047] [--settle 100,300,600,1000]
python3 work/fp-test/fp-ui.py                        # pantalla negra con el círculo; Esc sale
```

Opciones de `fp-test.py`: `--tries N` (diagnóstico: N toques y cancela),
`--sweep` (18 toques; con `fp-ui.py --sweep` cicla el gris del disco),
`--bright-sweep a,b,c` (escribe `fod_brightness` por captura, restaura 1623).
`--settle` requiere el parche `tools/el721-live/0005-el721-live-diagnostics.patch`
(ya aplicado en el árbol de build de la tableta). Sin `--tries` hace inscripción
completa (17 toques) + verificación mismo dedo / otro dedo.

Logs: `/var/log/gts9u-fingerprint-secure/{sec_nvm,spdaemon,owner}.log` y
`fp-test-*.log` (copiados a `work/fp-test/`).

## 8. Compilar

**libfprint EL721** (en la tableta, aarch64): `tools/build-x810-libfprint-el721.sh`
(aplica 0001-0004). Recompilación rápida del árbol existente:
`ninja -C work/libfprint-el721/libfprint/build`. No se instala: el test usa
`LD_LIBRARY_PATH`/`GI_TYPELIB_PATH` del build.

**Kernel** (árbol en `~/src/kbuild/linux-7.2`, preparado con
`kernel/prepare.sh` sobre `linux-7.2.tar.xz`; `.config` del port):

```sh
export LLVM=1 KBUILD_BUILD_USER=x810-reproducible KBUILD_BUILD_HOST=x810-reproducible \
       KBUILD_BUILD_TIMESTAMP='1970-01-01 00:00:00 UTC' KBUILD_BUILD_VERSION=1
make -j$(nproc) HOSTCFLAGS="-include $PWD/../u128-fix.h" Image.gz   # BTF desactivado en este árbol
```

`u128-fix.h` (en `tools/el721-live/`) solo hace falta si los headers del host
son de Linux ≥7.3. En una PC x86_64 hay que compilar cruzado
(`ARCH=arm64 LLVM=1`).

**Imagen de boot** (Samsung ABL, v4, DTB anexado, footer AVB):
`tools/el721-live/make-boot.sh <Image.gz> <appended.dtb> <out.img>`
(`appended.dtb` está en el bundle privado, `fod-test/work/`).

**Flashear** (solo con autorización explícita): `pkexec dd if=out.img of=/dev/sda21 bs=1M conv=fsync`
(sda21 = `boot`). **Restaurar**: OrangeFox → Install Image → Boot con
`boot-ORIGINAL-respaldo.img` (microSD `x810-fod-test/`, sha `6140c09f…`), o `dd`.

## 9. Estado de la tableta al cerrar esta sesión

- Boot activo: `boot-fodbright.img` (sha `dc63b808…`), kernel de prueba con
  `fod_brightness`. El original está respaldado (arriba).
- Userdata de Android **formateado**; super/vendor/system intactos.
- Respaldos de particiones (efs, sec_efs, persist, persistent, keymaster, cabecera
  de super): `~/src/fp-backup/20261128-212727` y microSD `x810-fp-backup/`.
  **Privados: nunca subirlos a git.**
- No hay huellas inscritas.
- firewalld: workaround `IPv6_rpfilter=no` (PR upstream
  iamSlightlyWind/x810-fedroid#2); volver a `strict` cuando el kernel traiga
  `CONFIG_NFT_FIB_INET`.

## 10. Qué está en GitHub y qué no

- **GitHub (fork `hychian/x810-fedroid`, rama `feat/fts1ba90a-fod`)**: drivers
  de kernel, parches 0001-0004, este documento, `tools/el721-live/`
  (scripts, fuente del owner, parche de diagnóstico 0005).
- **Solo en el bundle privado (microSD `x810-handoff-20261128/`)**: blobs de
  Samsung (`fp-hal/libsfp_sensor.so`, `apex_payload.img`), shims compilados,
  binario del owner, logs de pruebas, `appended.dtb`, imágenes de boot,
  notas de memoria de Claude. Contienen material propietario/específico del
  equipo: no publicarlos.
