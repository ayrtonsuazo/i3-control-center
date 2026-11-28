# Instalación paso a paso

Pasos para dejar el escritorio i3 de este proyecto funcionando en Fedora 44 con X11.

## 1. Sesión X11

Elige **i3** en la pantalla de login de LightDM, no Hyprland.

Para que i3 entre por defecto (requiere `sudo`):

```bash
sudo mkdir -p /etc/lightdm/lightdm.conf.d
printf '[Seat:*]\nuser-session=i3\n' | sudo tee /etc/lightdm/lightdm.conf.d/50-i3-default.conf
```

## 2. Paquetes

```bash
sudo dnf install -y i3 polybar picom feh dunst xclip maim ydotool \
  NetworkManager bluez brightnessctl pavucontrol \
  ncmpcpp mpd playerctl cava fastfetch alacritty \
  python3-gobject gtk3 gnome-network-displays
```

- `voxtype` no está en los repositorios de Fedora. Instálalo según su documentación y comprueba que `voxtype --version` funciona.
- `tty-clock` no está en Fedora. El reloj del widget es de texto.
- Las fuentes **Iosevka Nerd Font** y **feather** deben estar en `~/.local/share/fonts/` o instaladas en el sistema. Sin ellas, los iconos no se ven.

## 3. Copiar los archivos

Desde la carpeta del proyecto:

```bash
D=~/Documentos/I3
mkdir -p ~/.local/bin ~/.config/polybar/purple ~/.config/mpd ~/.config/cava ~/.config/i3

cp $D/scripts/* ~/.local/bin/
chmod +x ~/.local/bin/control-center.py ~/.local/bin/control-center-toggle.sh ~/.local/bin/widgets.sh ~/.local/bin/lock-screen ~/.local/bin/music-widget.py ~/.local/bin/music-widget-launch.sh ~/.local/bin/music-widget-open.sh ~/.local/bin/screenshot-area.sh

cp $D/polybar/purple/config.ini $D/polybar/purple/launch.sh ~/.config/polybar/purple/
chmod +x ~/.config/polybar/purple/launch.sh

cp $D/mpd/mpd.conf ~/.config/mpd/
cp $D/cava/config ~/.config/cava/
cp $D/i3/config ~/.config/i3/config
```

Pon tu fondo de escritorio en `~/Imágenes/Wallpapers/fondo.png` (o cambia la ruta en la línea `feh` de `~/.config/i3/config`).

**Antes de copiar `i3/config`, haz copia de tu configuración actual** si ya tienes una:

```bash
cp ~/.config/i3/config ~/.config/i3/config.antes-del-proyecto
```

## 3b. Trackpad (tocar para clic, dos dedos para clic derecho)

```bash
sudo cp ~/Documentos/I3/x11/30-touchpad.conf /etc/X11/xorg.conf.d/30-touchpad.conf
```

Cierra sesión y vuelve a entrar para que se aplique.

## 4. Servicios de usuario

```bash
# Enmascara DMS para que no dibuje barras encima de i3
systemctl --user mask dms.service

# Música (mpd) al iniciar sesión
systemctl --user enable --now mpd.service
```

Si usas Hyprland también, no enmascares DMS. En ese caso, quita la línea `mask` y no uses el centro de control en i3 a la vez que DMS.

## 5. Arrancar i3

Cierra sesión de Hyprland si la tienes abierta y entra en **i3**. Al iniciar, la configuración ya:

- arranca Polybar con el tema morado,
- ajusta el entorno a X11 y limpia las variables de Hyprland,
- arranca `ydotoold`, dunst, voxtype y los widgets,
- fija el teclado en `latam`.

Si no ocurre, recarga con `Mod+Shift+c`.

## 6. Comprobar

Ejecuta estos comandos en una terminal:

```bash
pgrep -c -x polybar        # debe dar 1
pgrep -c -x ydotoold       # debe dar 1
pgrep -c -x dunst          # debe dar 1
systemctl --user is-active voxtype.service mpd.service   # active active
setxkbmap -query | grep layout                           # latam
```

Después prueba:

| Qué | Cómo |
|---|---|
| Centro de control | `Mod+c` o el icono de encendido de la barra |
| Dictado | `Mod+t`, habla, `Mod+t` otra vez |
| Captura | `Print` |
| Terminal | `Mod+Enter` |

## 7. Problemas frecuentes

- **Aparece una segunda barra arriba.** Recarga i3 con `Mod+Shift+c`. Si sigue, revisa que `i3bar-fallback` tenga `mode invisible` en `~/.config/i3/config`.
- **El dictado no escribe.** Comprueba `ydotoold` (`pgrep -x ydotoold`). Si no corre, `ydotoold &`. Luego mira el registro: `journalctl --user -u voxtype.service -n 30`.
- **Los widgets no aparecen.** Ejecuta `~/.local/bin/widgets.sh`. Se lanzan con `setsid`, así que no se cierran al terminar la terminal.
- **La barra no muestra algún icono.** Falta la fuente Nerd Font. Reinstálala y reinicia Polybar con `polybar-msg -p $(pgrep -x polybar) cmd restart`.
- **El teclado no es latam.** Ejecuta `setxkbmap -layout latam` y comprueba que la línea esté en `~/.config/i3/config`.
- **El centro de control no abre el cast.** Instala `gnome-network-displays`.
- **Un dispositivo Bluetooth no empareja.** Los que piden PIN no funcionan con el agente sin entrada. Empareja ese dispositivo desde `bluetoothctl` en una terminal.

## 8. Actualizar el proyecto

Si cambias algo en `~/.config/` o `~/.local/bin/`, copia el cambio de vuelta a esta carpeta para que el proyecto quede al día.
