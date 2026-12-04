# Lista de comprobación antes de promover a estable

Repásala en la tablet con la build de **prueba** instalada (Tab Companion →
Actualizaciones → canal **Prueba**). Si todo está marcado, promuévela con
*Actions → Promote stable → Run workflow* y su tag `x810-fedora-port-build-<número>`.

Build: `x810-fedora-port-build-________` · Fecha: ________

- [ ] **Arranque**: enciende en frío y llega a GDM sin pantalla negra; `journalctl -b -p err` sin errores nuevos.
- [ ] **Pantalla y táctil**: 120 Hz en Ajustes → Pantallas; el toque cae donde tocas en las cuatro esquinas.
- [ ] **Wi-Fi**: conecta a una red de 5 GHz y abre una web; vuelve a conectar tras reiniciar.
- [ ] **Bluetooth**: empareja un auricular o ratón y funciona.
- [ ] **Audio**: los cuatro altavoces suenan y el micrófono graba (Ajustes → Sonido).
- [ ] **Carga**: con el cargador PD sube el porcentaje; con carga rápida activada en Tab Companion negocia PPS.
- [ ] **Suspensión**: cierra la funda o pulsa Power, espera un minuto y despierta; Wi-Fi y táctil siguen vivos. Repítelo tres veces.
- [ ] **Cámaras**: las dos abren en la app de cámara.
- [ ] **Rotación**: sin teclado la pantalla gira sola; con el teclado puesto aparece la opción de rotación automática.
- [ ] **Teclado**: la funda teclado escribe y el touchpad mueve el puntero.
- [ ] **S Pen**: escribe con presión; Tab Companion muestra "Insertado"/"No insertado" al sacarlo y meterlo.
- [ ] **Vídeo**: un vídeo en Moonlight o un reproductor usa decodificación por hardware.
- [ ] **Monitor externo**: (si lo usas) un monitor USB-C/HDMI muestra imagen.
- [ ] **Lo nuevo de esta build**: cada arreglo que trae la build, probado en el caso que arregla.
