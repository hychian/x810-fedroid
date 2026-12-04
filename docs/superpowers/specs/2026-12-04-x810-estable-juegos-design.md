# X810 estable para uso diario, con Steam (FEX) y Moonlight — diseño

Fecha: 2026-12-04 · Estado: aprobado por el dueño (2026-12-04)

## Intención

El dueño usa una Galaxy Tab S9+ (SM-X810) con este port de Fedora y quiere una
versión **estable para el día a día**. Lo que le molesta son **las cosas que no
funcionan**; la distribución le da igual. Además quiere **jugar**: Steam
(juegos x86 de PC traducidos con FEX) y Moonlight (streaming desde un PC).

"Estable" aquí significa dos cosas:

1. lo que usa a diario funciona y está comprobado en la tablet;
2. una actualización no le rompe el sistema: lo que recibe por Tab Companion
   ya se probó antes.

## Objetivos

- Un canal **estable** de versiones de x810-fedroid, separado de cada commit
  en `main`, que Tab Companion sigue por defecto.
- Compilaciones reproducibles que no se rompan solas por dependencias externas
  que desaparecen.
- Steam por FEX y Moonlight funcionando en la tablet, sin que un fallo de
  Steam/FEX afecte al sistema base.
- Arreglar los fallos de hardware que el dueño se encuentra en el día a día
  (lista y orden abajo, pendiente de su prioridad).

## No objetivos

- Ubuntu o un port nuevo: se descartó, Fedora ya corre en la X810.
- Instalar en microSD: se descartó por velocidad; la instalación se queda en
  `userdata` como hoy.
- NPU/HTP y bypass de carga: no hay una vía segura a corto plazo.
- Juegos de Android, Waydroid, emuladores de consola (se pueden añadir luego).

## Anti-objetivos (sería un fracaso aunque "funcione")

- Que una versión marcada estable no arranque o pierda Wi-Fi, pantalla o carga.
- Que actualizar Steam/FEX pueda romper el sistema base.
- Que la imagen base crezca varios GB por los juegos.
- Que la compilación vuelva a quedar rota semanas sin que nadie lo note.

## Restricciones encontradas

- **Instantáneas de Fedora caducan.** `Fedora-44-updates-20261101.0` ya da
  404 en kojipkgs; la compilación del 3-dic solo funcionó por la caché de DNF.
  Kojipkgs conserva pocas semanas de composes de updates.
- **Firmware privado.** El payload está en `hychian/x810-firmware-private`
  (release `fw-x810-20261203`), descargado con el secreto
  `X810_FIRMWARE_TOKEN`. No puede publicarse.
- **Cómo eligen versión los actualizadores de Tab Companion:**
  - kernel/boot (`x810_kernel_update.py`): `releases/latest`, exige
    `prerelease == false`;
  - port (`updates.py`): la última ejecución *push* exitosa del workflow y su
    release `…-build-<run_id>`, exige `prerelease == false`.
  Hoy cada push a `main` publica una release "latest": no hay separación entre
  probar y estable.
- **Kernel ya apto para FEX:** páginas de 4K, `binfmt_misc`, `uinput`,
  `hid-steam`, `xpad`, `hid-playstation`, `hid-nintendo`. Turnip (Vulkan)
  funciona. No hacen falta parches de kernel para jugar.
- **Fedora empaqueta FEX:** `fex-emu` (+ `-thunks`, `-filesystem`) y
  `fex-emu-rootfs-fedora` (imagen erofs x86 de Fedora). Steam no está
  empaquetado para aarch64 fuera de Asahi.

## Enfoques considerados

### Juegos

| | A. Todo en la imagen | B. Base limpia + capa de juegos (**elegido**) |
|---|---|---|
| Qué trae la imagen | FEX, rootfs x86, Steam | FEX y Moonlight; rootfs x86 y Steam se instalan al primer uso |
| Tamaño | +2–3 GB, CI más lento | + decenas de MB |
| Actualizaciones | Steam/FEX congelados con la imagen | La capa se actualiza aparte |
| Si se rompe Steam | Se rompe dentro de la base | Se repara solo la capa |
| Primer uso | Inmediato | Necesita internet y unos minutos |

El dueño eligió **B**.

### Canal estable

1. **Promoción de releases (elegido, decisión mía):** cada push a `main` publica
   como *pre-release* ("prueba"). Un workflow manual `promote-stable` marca
   una release ya validada como estable (no prerelease + latest). Tab Companion
   sigue solo lo estable por defecto y puede optar por "prueba".
   Es el cambio más pequeño: los actualizadores ya rechazan pre-releases.
2. Rama `stable` con su propio workflow: duplica CI y complica los merges.
3. Etiquetas manuales sin cambiar CI: el actualizador de port se basa en
   ejecuciones de workflow, no en etiquetas; no encaja.

## Diseño

### Fase 1 — Compilación que no se rompe sola

- El job `plan` comprueba que los composes fijados (base y updates) responden
  en kojipkgs **antes** de compilar. Si no, falla en segundos con un mensaje
  que dice qué compose sustituir.
- Herramienta `tools/bump-fedora-updates-compose.py`: busca el compose de
  updates más reciente que exista y actualiza el workflow.
- Workflow programado semanal que ejecuta esa comprobación y abre/falla de forma
  visible si el compose fijado desapareció. (Decisión mía: aviso, no
  actualización automática, para que un cambio de paquetes nunca llegue sin
  pasar por "prueba".)
- Repin inmediato a un compose vivo (hoy `Fedora-44-updates-20261203.0`).

### Fase 2 — Canal estable

- x810-fedroid: las releases de push salen con `prerelease: true`.
  `prune_old_releases` nunca borra la release estable vigente.
- Nuevo workflow `promote-stable.yml` (`workflow_dispatch`, input: tag) que
  verifica que la release está completa (mismos assets que exige hoy el
  publicador) y la marca no-prerelease + latest.
  Volver atrás es el mismo workflow con el tag estable anterior (decisión
  mía): Tab Companion lo ofrece entonces como actualización.
- Tab Companion:
  - kernel: sin cambios para estable (ya usa `latest`).
  - port: deja de usar "última ejecución push" y usa la release `latest`
    (estable); en canal "prueba" usa la pre-release más reciente.
  - selector de canal "Estable / Prueba" en Actualizaciones, por defecto
    Estable.
- Lista de validación en la tablet (`docs/STABLE-CHECKLIST.md`) que se repasa
  antes de promover: arranque, pantalla y táctil, Wi-Fi, BT, audio, carga PD,
  suspensión y reanudación, cámaras, rotación, teclado, S Pen, y los arreglos
  nuevos de esa versión.

### Fase 3 — Juegos (enfoque B)

En la imagen base (vía `build-rootfs.sh`, paquetes del compose fijado):

- `fex-emu`, `fex-emu-thunks`, `erofs-fuse`, `squashfuse`.
- Moonlight: `moonlight-qt` (de RPM Fusion fijado, si se puede fijar
  reproduciblemente; si no, se instala desde Flathub en el primer uso).

Capa de juegos, herramienta `x810-games` (+ entrada "Instalar Steam" en el menú
y botón en Tab Companion):

- `x810-games install`: instala `fex-emu-rootfs-fedora` (dnf), descarga el
  bootstrap oficial de Steam, verifica su firma/sha y lo deja en
  `~/.local/share/x810-steam`; crea la entrada "Steam" que lo lanza con FEX.
- `x810-games update` / `repair` / `remove`: la capa se gestiona entera sin
  tocar el sistema base.
- Turnip para los juegos x86: vía thunks de Vulkan/GL de FEX (o Mesa x86 del
  rootfs si los thunks no bastan); a decidir en el spike.

**Spike previo (desechable), en la tablet:** antes de empaquetar, probar a mano
FEX + rootfs de Fedora + Steam con dos juegos (uno Vulkan nativo de Linux, uno
Windows por Proton/DXVK). Medir si arranca, FPS y temperatura. Lo que salga
decide thunks vs Mesa x86 y si el rootfs de Fedora trae las librerías de 32 bits
que necesita el cliente de Steam.

### Fase 4 — Fallos de hardware

Candidatos, a ordenar según lo que el dueño use:

1. Huella (EL721): el rebase de libfprint está hecho; falta validar en tablet.
2. Carga con hub USB (lenta o no carga): falta descripción del fallo.
3. #36 cortes de carga con PPS keepalive.
4. #34 USB-C deja de detectar tras desconectar OTG.
5. #35 USB 3 cae a USB 2.0.
6. S Pen: validar `pen_docked` y la escritura en la tablet.

Cada arreglo entra por "prueba", se valida en la tablet y solo entonces se
promueve a estable.

### Fase 5 — Salto a Fedora 45

La estable 1.0 sale en **Fedora 44** (todo lo validado en la tablet está en 44;
F44 tiene soporte hasta ~junio de 2027). Después se migra a **Fedora 45**
(publicado el 2026-10-28, soporte hasta ~finales de 2027) por el canal
"prueba": composes de F45, recompilar los paquetes propios (libssc, libfprint,
etc.), repasar la lista de validación y promover. Si el spike de juegos muestra
que Mesa/FEX de F44 se quedan cortos, esta fase se adelanta.

## Orden

1. Fase 1 (es corta y evita que todo lo demás se bloquee).
2. Fase 2.
3. Spike de juegos → Fase 3.
4. Fase 4, en el orden que diga el dueño. Puede intercalarse con 3.
5. Fase 5, antes del fin de soporte de F44.

## Lo que queda a criterio de quien lo construya

- Formato exacto del mensaje de error y del aviso semanal.
- Nombres de ficheros y comandos internos de `x810-games`.
- Cómo verificar el bootstrap de Steam (firma GPG del repo de Valve o sha
  fijado).
- Cómo guarda Tab Companion el canal elegido (mismo fichero de config que
  `port_repo`).
