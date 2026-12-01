# Escritorio i3: barra, widgets y centro de control

Configuración de i3 en Fedora 44 (X11): barra Polybar morada, widgets flotantes, dictado por voz con voxtype y un centro de control para Wi-Fi, Bluetooth, volumen, brillo, cast y energía.

- **Instalación paso a paso:** [INSTALACION.md](INSTALACION.md)

## Estructura

```
I3/
├── README.md                     este resumen
├── INSTALACION.md                instrucciones de instalación
├── i3/config                     configuración de i3
├── polybar/purple/
│   ├── config.ini                barra morada (colores en [colors])
│   └── launch.sh                 reinicia Polybar con el tema
├── scripts/
│   ├── lock-screen               bloqueo con i3lock
│   ├── music-widget.py           reproductor (píldora + tarjeta, playerctl)
│   ├── music-widget-launch.sh    lanza el reproductor arriba al centro
│   ├── music-widget-open.sh      clic en el título de la barra: abre o expande
│   ├── system-widget.py          rendimiento, RAM por aplicación, GPU y perfil de energía
│   ├── system-widget-toggle.sh   muestra u oculta el widget de rendimiento
│   ├── screenshot-area.sh        captura de área: guarda y copia
│   ├── control-center.py         centro de control (GTK3)
│   ├── control-center-toggle.sh  abre o cierra el panel
│   └── widgets.sh                widgets flotantes: fetch, reloj, música, cava
├── mpd/mpd.conf                  mpd (biblioteca ~/Música)
└── cava/config                   visualizador en tonos turquesa
```

## Atajos

| Atajo | Acción |
|---|---|
| `Mod+Enter` | Terminal |
| `Mod+b` / `Mod+n` / `Mod+m` | Chrome / Thunar / Geary |
| `Mod+d` | Lanzador (rofi) |
| `Mod+c` | Centro de control |
| `Mod+t` | Dictado (pulsa para empezar, otra vez para parar) |
| `Print` | Captura de área al portapapeles |
| `F11` | Captura con Flameshot |
| `Mod+Shift+x` | Bloquear pantalla |
| `Mod+Shift+c` | Recargar i3 |

El icono de encendido de la barra (extremo derecho) también abre y cierra el centro de control.

## Centro de control

Se abre arriba a la derecha, debajo de la barra. Todo con iconos:

- **Wi-Fi:** interruptor, buscar redes y lista (pulsa una red para conectar o desconectar).
- **Bluetooth:** interruptor, buscar, y lista de dispositivos (conectar, desconectar o emparejar).
- **Volumen y brillo:** deslizadores.
- **Energía:** cast (Miracast), suspender, reiniciar y apagar. Reiniciar y apagar piden confirmación.

Escape lo cierra.

## Pendiente

- Probar el dictado de punta a punta.
- Poner música en `~/Música`.
- Reloj de texto (no hay `tty-clock` en Fedora).
- Ajustar los colores de la barra a la referencia si hace falta.

## Reproductor

- Píldora arriba al centro. Pulsa el título de la barra o la píldora para expandirla.
- Tarjeta: menú (abre ncmpcpp), anterior, play/pausa, siguiente y corazón. El corazón añade la canción actual a `~/.config/music-widget/favoritos.txt`.

## Estado del sistema y energía

Se muestra u oculta al pulsar la batería o la memoria de la barra. Widget arriba a la derecha con CPU, temperatura, memoria, swap y GPU, y tres botones para el perfil de energía (ahorro, normal, potencia) mediante `powerprofilesctl`.

## Google Calendar

- `scripts/gcal-auth.py`: autoriza una vez con tu cuenta (solo lectura) y guarda el token en `~/.config/calendar-reminders/`.
- `scripts/gcal-sync.py`: descarga los eventos de 3 meses atrás a 6 meses adelante. El demonio de avisos lo ejecuta cada 15 minutos.
- Los eventos aparecen en el calendario junto a tus recordatorios, marcados con `G`.
- Avisos 10 minutos antes de cada evento con hora, y un aviso si hay que volver a autorizar.
- Requiere `google-api-python-client` y `google-auth-oauthlib` (`pip install --user`).
