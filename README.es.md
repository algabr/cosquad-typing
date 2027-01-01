# Cosquad Typing

[English](README.md) · [العربية](README.ar.md) · [中文](README.zh.md) · **Español**

> **Basado en [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR), el modelo de reconocimiento de voz de código abierto de Telegram.**
> Cosquad Typing es un proyecto independiente y no una aplicación de Telegram.

Habla, y el texto aparece donde está tu cursor: en una terminal, en un navegador o en cualquier otra aplicación. Conoce 73 idiomas.
Cada uno se descarga una sola vez (de 30 a 40 MB); después todo funciona en este ordenador, sin internet. Las grabaciones nunca se
guardan, y el micrófono solo está abierto mientras grabas o lo pruebas.

**En Windows**

![Vídeo: hablar en inglés en el Bloc de notas y en árabe en una página web en Windows 11, y después los ajustes](docs/cosquad-typing-windows.gif)

[Descargar este vídeo con sonido](../../raw/main/docs/cosquad-typing-windows.mp4) (60 segundos, 1,7 MB)

**En Linux**

![Vídeo: hablar en inglés en una terminal y en árabe en un editor, y después los ajustes](docs/cosquad-typing.gif)

[Descargar este vídeo con sonido](../../raw/main/docs/cosquad-typing.mp4) (53 segundos, 1 MB)

**[Descargar la aplicación](../../releases/latest)** para Windows 10 y 11, y para Debian, Ubuntu, Linux Mint y Kali. Cómo instalarla:
[más abajo](#instalar-actualizar-y-quitar).

## Uso

1. Abre **Cosquad Typing** desde el menú de aplicaciones o el menú Inicio. La primera vez, una ventana te ayuda a elegir tu idioma,
   probar el micrófono y decir una primera frase. Después, una pequeña barra se queda encima de las demás ventanas.
2. Haz clic donde deba ir el texto.
3. **Mantén pulsado Ctrl+Shift+Space mientras hablas** y suéltalo para terminar. O púlsalo para empezar y otra vez para terminar.
   Un clic en el logo de la barra hace lo mismo.
4. El texto aparece en tu cursor. La aplicación nunca pulsa Intro por ti.

La barra: **logo** (graba; rojo mientras graba) | **estado** | **idioma** | **ajustes** | **salir**. Mientras grabas, los dos últimos
son **terminar** (✓) y **cancelar** (✕), que borra el texto ya escrito. Arrastra la barra para moverla. Haz clic derecho en ella para
ver un menú rápido.

Los ajustes tienen cinco páginas: **General** (atajo, idioma, abrir al iniciar sesión, forma de la barra y colores), **Idiomas**,
**Modo de escritura**, **Mis palabras** y **Textos recientes**.

![Los ajustes](docs/settings-es.png)

### Idiomas

- **Añadir**, en la página Idiomas, descarga un idioma, lo comprueba y lo deja listo; no hace falta reiniciar la aplicación. Si se
  pierde la conexión, no pasa nada: la descarga sigue donde se quedó. **Quitar** libera el espacio.
- El botón de idioma de la barra muestra tus idiomas. **Automático** elige entre ellos por sí solo. Necesita unos 3 segundos de voz
  para ser fiable, así que elige tú el idioma para las frases cortas. Cada grabación es en un solo idioma.
- Algunos idiomas tienen variantes, como los dialectos árabes o el chino tradicional. Elige una junto a **Quitar**.
- «Muy bueno», «Bueno», «Aceptable» y «Básico» vienen de las pruebas de los creadores de los modelos. Pasa el ratón por la palabra
  para ver el número.
- Cada idioma añadido necesita unos 50 MB de memoria.

### Modos de escritura

Elige uno en los ajustes; la página muestra un ejemplo de cada uno:

| Modo | Cuándo se escribe el texto | Conviene saber |
|---|---|---|
| **Mientras hablo: con cuidado** (el habitual) | Unos 2 segundos después de ti | Las palabras equivocadas se corrigen después de cada frase y al final |
| **Mientras hablo: rápido** | Cada palabra al instante | A menudo se borran palabras y se escriben de nuevo |
| **Al terminar** | De una vez, al final | Nunca se borra nada |

El texto final es el mismo en los tres. La aplicación corrige con la tecla Retroceso, y solo el texto que acaba de escribir: si
escribes o haces clic mientras hablas, todo lo anterior se queda como está, y puedes copiar el texto correcto desde **Textos
recientes**.
**Si cambias de ventana** antes de que el texto esté completo, deja de escribir allí y copia el texto entero.
**Si una ventana va muy lenta,** puede perder palabras. La aplicación se da cuenta y te avisa; el texto completo está en **Textos
recientes**.

### Más

- **Mis palabras:** corrige lo que suele escribir mal. Indica las palabras que escribe y las que tú quieres, como `engine x` y
  `nginx`. Selecciona las palabras equivocadas en tu último texto, escríbelas, o haz clic en el primer cuadro y dilas. En el primer
  cuadro no importan las mayúsculas ni las formas árabes como ا/أ y ه/ة; el segundo se usa tal cual.
- **Escribir comandos en terminales** (página Modo de escritura): una sola frase se escribe como un comando: `list all files`, no
  `List all files.` Si hay varias frases, se dejan como están. VS Code no está incluido, porque desde fuera su editor y su terminal
  parecen iguales.
- **Atajo:** haz clic en **Cambiar** y pulsa las teclas nuevas.
- **Textos recientes** guarda los 10 últimos para copiarlos otra vez; se olvidan al salir.
- **La forma de la barra** (página General): la barra entera, solo el **logo** redondo, que se abre al pasar el ratón, o nada hasta
  que grabes. El icono del panel (en Windows, junto al reloj) muestra u oculta la barra.
- **Colores:** oscuro, claro o automático, como tu escritorio.
- **Idioma de la aplicación:** sus páginas y mensajes están en inglés, árabe, chino y español. Automático sigue el de tu sistema.
- **¿No se oye nada?** Las barras junto al tiempo se mueven cuando el micrófono oye algo. En VMware, comprueba que la tarjeta de sonido
  esté conectada y que el equipo anfitrión deje a VMware usar el micrófono.
- Una grabación se detiene sola después de 10 minutos.

Revisa los números, las horas y los nombres antes de enviar: son los errores más comunes.

### En Windows

Todo lo anterior es igual. Conviene saber algunas cosas:

- El texto se escribe como si fueran teclas, así que lo que tengas en el portapapeles se queda ahí.
- Mientras dictas, la aplicación observa el teclado para darse cuenta de lo que escribes tú. No guarda ni envía nada de eso, y deja de
  hacerlo cuando el texto está escrito.
- Windows no deja que ninguna aplicación escriba en un programa que **se ejecuta como administrador**. La aplicación te avisa y copia el
  texto.
- **¿Windows no le deja usar el micrófono?** Permítelo en la configuración de Windows: Privacidad > Micrófono, y allí permite que las
  aplicaciones de escritorio accedan al micrófono.

### En Wayland

La aplicación funciona en escritorios X11 (como Xfce y Cinnamon) y en escritorios Wayland que tengan XWayland. En Wayland, los programas
no pueden ver tus teclas ni tus ventanas, así que algunas cosas cambian:

| | GNOME, KDE | Sway, labwc, Hyprland, niri, river |
|---|---|---|
| **Atajo** | Tu escritorio pregunta una vez si la aplicación puede usarlo. Mantenlo pulsado o púlsalo una vez | Añade la línea de la página General a la configuración de tu escritorio. Púlsalo para empezar y para terminar |
| **Escritura** | Tu escritorio pregunta una vez si la aplicación puede escribir. En GNOME, activa «Allow Remote Interaction» | Funciona sin preguntar |
| **Comandos en terminales** | No: el escritorio no dice qué aplicación está en uso | Sí |

- El texto siempre aparece **al terminar**, de una vez. Los otros dos modos de escritura necesitan X11.
- Si dices que no, el texto solo se copia. El botón **Permitir** de la página General vuelve a preguntar.
- La aplicación pega con Shift+Insert. Si una ventana no acepta el texto, te avisa y deja el texto en el portapapeles.
- Lo que tenías en el portapapeles vuelve más o menos un segundo después, o hasta 6 segundos después si la ventana puede seguir ocupada.
- Probada con GNOME 51, KDE (KWin 6.7), Sway 1.12 y labwc 0.20. Las líneas para Hyprland, niri y river no están probadas.

## Instalar, actualizar y quitar

### Windows

Descarga el archivo que termina en `_windows.exe` de la [última versión](../../releases/latest) y ábrelo. Instala la aplicación solo para
ti y no pide contraseña de administrador. Es para Windows 10 y 11 de 64 bits. En ordenadores con procesador ARM también funciona, pero el
texto llega unos segundos más tarde.

Windows puede mostrar una ventana azul, **«Windows protegió su PC»** (Windows protected your PC), porque la aplicación todavía no está
firmada. Haz clic en **Más información** (More info) y luego en **Ejecutar de todas formas** (Run anyway). Para asegurarte de que tienes
el archivo correcto, compara su SHA-256 con el de la página de la versión: `Get-FileHash <file>` en PowerShell.

Para actualizar, abre el instalador de la versión nueva: cierra por sí solo la aplicación en marcha. Para quitar la aplicación, usa la
lista de aplicaciones de la configuración de Windows. Tus idiomas, palabras y ajustes están en `%LOCALAPPDATA%\Cosquad Typing`.

### Linux

Descarga el archivo `.deb` de la [última versión](../../releases/latest), abre una terminal en la carpeta donde está e instálalo:

    sudo apt install ./cosquad-typing_*_amd64.deb

Es para Debian 12, Ubuntu 24.04, Kali, Linux Mint 22 y versiones posteriores, en ordenadores Intel y AMD de 64 bits. Oye el micrófono a
través de PipeWire; no se ha probado en ordenadores que todavía usan solo PulseAudio. Para quitar la aplicación:
`sudo apt remove cosquad-typing`

Hasta la versión 0.8, esta aplicación se llamaba Voice Typing. El paquete nuevo sustituye al antiguo, y la primera vez que se abre,
Cosquad Typing recupera tus ajustes, palabras e idiomas. Ábrela una vez por tu cuenta, aunque la antigua se abriera al iniciar sesión.

La aplicación se reinicia sola unos segundos después de una actualización. La primera vez que se abre tras actualizar desde la 0.5 o
anterior, descarga una vez el inglés y el árabe, porque ya no forman parte del paquete. Los idiomas están en
`~/.local/share/cosquad-typing`.

## Para desarrolladores

Cómo compilar la aplicación y qué hay en cada carpeta del proyecto está [en la página en inglés](README.md#build).

Los idiomas vienen de [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR), en Hugging Face. La aplicación solo pide los archivos a
ese servidor, y no envía nada sobre ti ni sobre tu voz.

## Licencia

Hecho por Cosquad. GPL-3.0 o posterior, ver [LICENSE](LICENSE). El trabajo de otros que contiene está en [THIRD-PARTY.md](THIRD-PARTY.md).
