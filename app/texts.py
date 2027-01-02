"""The app's own texts in other languages. The English text is the key, so a text without a translation is shown in English."""

from PyQt6.QtCore import QCollator, QLocale, QObject, Qt, pyqtSignal

NAMES = {"en": "English", "ar": "العربية", "zh": "中文", "es": "Español"}  # each in its own language

# English, Arabic, Chinese, Spanish. {names} are filled in by the app.
TEXTS = (
    # Words used in several places
    ("Automatic", "تلقائي", "自动", "Automático"),
    ("Add", "إضافة", "添加", "Añadir"),
    ("Remove", "إزالة", "移除", "Quitar"),
    ("Cancel", "إلغاء", "取消", "Cancelar"),
    ("Edit", "تعديل", "编辑", "Editar"),
    ("Copy", "نسخ", "复制", "Copiar"),
    ("✓ Copied", "✓ تم النسخ", "✓ 已复制", "✓ Copiado"),
    ("Change", "تغيير", "更改", "Cambiar"),
    ("Try again", "حاول مجددًا", "重试", "Reintentar"),
    ("Back", "السابق", "上一步", "Atrás"),
    ("Next", "التالي", "下一步", "Siguiente"),
    ("Done", "تم", "完成", "Listo"),
    ("Quit", "إنهاء", "退出", "Salir"),
    ("Finish", "إنهاء التسجيل", "完成录音", "Terminar"),
    ("Microphone", "الميكروفون", "麦克风", "Micrófono"),
    ("Logo", "الشعار", "徽标", "Logo"),
    ("Language", "اللغة", "语言", "Idioma"),
    ("→", "←", "→", "→"),

    # The bar
    ("Loading…", "جارٍ التحميل…", "加载中…", "Cargando…"),
    ("Loading {percent}", "تحميل {percent}", "加载 {percent}", "Cargando {percent}"),
    ("No language", "لا توجد لغة", "没有语言", "Sin idioma"),
    ("Ready", "جاهز", "就绪", "Listo"),
    ("Starting…", "جارٍ البدء…", "启动中…", "Iniciando…"),
    ("Writing…", "جارٍ الكتابة…", "输入中…", "Escribiendo…"),
    ("Stopped", "متوقف", "已停止", "Detenido"),
    ("AUTO", "تلقائي", "自动", "AUTO"),
    ("Language: click to choose", "اللغة: انقر للاختيار", "语言：点击选择", "Idioma: haz clic para elegir"),
    ("Settings. Right-click the bar for a quick menu", "الإعدادات. انقر الشريط بالزر الأيمن لقائمة سريعة", "设置。右键点击工具条可打开快捷菜单",
     "Ajustes. Clic derecho en la barra para un menú rápido"),
    ("Cancel: throw this recording away", "إلغاء: حذف هذا التسجيل", "取消：丢弃这段录音", "Cancelar: descartar esta grabación"),
    ("Click to start and to finish.", "انقر للبدء وللإنهاء.", "点击开始，再次点击结束。", "Haz clic para empezar y para terminar."),
    ("Click to start and to finish. Or hold {shortcut} while you speak.", "انقر للبدء وللإنهاء. أو اضغط {shortcut} باستمرار أثناء الكلام.",
     "点击开始，再次点击结束。也可以按住 {shortcut} 说话。", "Haz clic para empezar y para terminar. O mantén pulsado {shortcut} mientras hablas."),
    ("Cosquad Typing: click to show or hide the bar", "انقر لإظهار شريط Cosquad Typing أو إخفائه", "Cosquad Typing：点击显示或隐藏工具条",
     "Cosquad Typing: haz clic para mostrar u ocultar la barra"),
    ("Add a language…", "إضافة لغة…", "添加语言…", "Añadir un idioma…"),
    ("Copy a recent text", "نسخ نص أخير", "复制最近的文本", "Copiar un texto reciente"),
    ("Languages…", "اللغات…", "语言…", "Idiomas…"),
    ("My words…", "كلماتي…", "我的词语…", "Mis palabras…"),
    ("Settings…", "الإعدادات…", "设置…", "Ajustes…"),

    # Messages in the bar
    ("No sound from the microphone. Is it connected and not muted?", "لا يصل صوت من الميكروفون. هل هو موصول وغير مكتوم؟",
     "麦克风没有声音。它已连接并且没有静音吗？", "No llega sonido del micrófono. ¿Está conectado y sin silenciar?"),
    ("No speech heard.", "لم يُسمع أي كلام.", "没有听到说话声。", "No se ha oído ninguna voz."),
    ("Click where the text should go first. It was copied instead.", "انقر أولًا في المكان الذي تريد الكتابة فيه. تم نسخ النص بدلًا من ذلك.",
     "请先点击要输入文字的位置。文本已改为复制。", "Primero haz clic donde deba ir el texto. Esta vez se ha copiado."),
    ("You changed windows, so the text was copied instead. Paste it where you want it.", "لقد غيّرت النافذة، لذلك تم نسخ النص. الصقه حيث تريد.",
     "你切换了窗口，所以文本已改为复制。请粘贴到需要的位置。", "Has cambiado de ventana, así que el texto se ha copiado. Pégalo donde quieras."),
    ("Couldn't press the paste keys, so the text was copied instead.", "تعذّر الضغط على مفاتيح اللصق، لذلك تم نسخ النص.",
     "无法按下粘贴键，所以文本已改为复制。", "No se han podido pulsar las teclas de pegar, así que el texto se ha copiado."),
    ("The text couldn't be written, so it was copied instead.", "تعذّرت كتابة النص، لذلك تم نسخه.", "无法输入文本，已改为复制。",
     "No se ha podido escribir el texto, así que se ha copiado."),
    ("This window didn't take the text, so it was copied instead.", "لم تقبل هذه النافذة النص، لذلك تم نسخه.", "这个窗口没有接收文本，已改为复制。",
     "Esta ventana no ha aceptado el texto, así que se ha copiado."),
    ("The speech engine is missing. Reinstall Cosquad Typing.", "محرك الكلام غير موجود. أعد تثبيت التطبيق.", "缺少语音引擎。请重新安装 Cosquad Typing。",
     "Falta el motor de voz. Vuelve a instalar Cosquad Typing."),
    ("The speech engine stopped. Record again to restart it.", "توقف محرك الكلام. سجّل مرة أخرى لإعادة تشغيله.", "语音引擎已停止。再次录音即可重新启动。",
     "El motor de voz se ha detenido. Graba otra vez para reiniciarlo."),
    ("pw-record is missing. Install it with: {command}", "البرنامج pw-record غير موجود. ثبّته بهذا الأمر: {command}", "缺少 pw-record。请用此命令安装：{command}",
     "Falta pw-record. Instálalo con: {command}"),
    ("No microphone was found. Is the sound card connected?", "لم يُعثر على ميكروفون. هل بطاقة الصوت موصولة؟", "没有找到麦克风。声卡已连接吗？",
     "No se ha encontrado ningún micrófono. ¿Está conectada la tarjeta de sonido?"),
    ("The microphone stopped. {why}", "توقف الميكروفون. {why}", "麦克风已停止。{why}", "El micrófono se ha detenido. {why}"),
    ("Can't use {shortcut}: {problem}. Choose another in Settings.", "لا يمكن استخدام {shortcut}: {problem}. اختر اختصارًا آخر في الإعدادات.",
     "无法使用 {shortcut}：{problem}。请在设置中另选一个。", "No se puede usar {shortcut}: {problem}. Elige otro en Ajustes."),
    ("The bar now shows only while you record. Click its icon in your panel to bring it back.",
     "يظهر الشريط الآن أثناء التسجيل فقط. انقر أيقونته في لوحة سطح المكتب لإعادته.", "工具条现在只在录音时显示。点击面板上的图标可以恢复显示。",
     "La barra ahora solo aparece mientras grabas. Haz clic en su icono del panel para recuperarla."),
    ("The new language is used from the next recording.", "ستُستخدم اللغة الجديدة من التسجيل القادم.", "新语言从下一次录音开始使用。",
     "El nuevo idioma se usará a partir de la próxima grabación."),
    # on Windows
    ("The bar now shows only while you record. Click its icon next to the clock to bring it back.",
     "يظهر الشريط الآن أثناء التسجيل فقط. انقر أيقونته بجانب الساعة لإعادته.", "工具条现在只在录音时显示。点击时钟旁边的图标可以恢复显示。",
     "La barra ahora solo aparece mientras grabas. Haz clic en su icono junto al reloj para recuperarla."),
    ("This window runs as administrator, and Windows lets no other app write in it. The text was copied instead.",
     "تعمل هذه النافذة بصلاحيات المسؤول، وWindows لا يسمح لتطبيق آخر بالكتابة فيها. لذلك تم نسخ النص.",
     "这个窗口以管理员身份运行，Windows 不允许其他应用在其中输入。文本已改为复制。",
     "Esta ventana se ejecuta como administrador y Windows no deja que otra aplicación escriba en ella. El texto se ha copiado."),
    ("Windows doesn't let apps use the microphone. Allow it in the Windows settings: Privacy > Microphone.",
     "لا يسمح Windows للتطبيقات باستخدام الميكروفون. اسمح بذلك في إعدادات Windows: الخصوصية > الميكروفون.",
     "Windows 不允许应用使用麦克风。请在 Windows 设置中允许：隐私 > 麦克风。",
     "Windows no deja que las aplicaciones usen el micrófono. Permítelo en la configuración de Windows: Privacidad > Micrófono."),
    # on the Mac
    ("Allowed.", "مسموح.", "已允许。", "Permitido."),
    ("Not allowed yet.", "غير مسموح بعد.", "尚未允许。", "Todavía no está permitido."),
    ("macOS doesn't let Cosquad Typing write into other apps yet, so the text was copied instead. Allow it in ⚙ > General.",
     "لا يسمح macOS لتطبيق Cosquad Typing بالكتابة في التطبيقات الأخرى بعد، لذلك تم نسخ النص. اسمح بذلك في ⚙ > عام.",
     "macOS 还不允许 Cosquad Typing 在其他应用中输入，所以文本已改为复制。请在 ⚙ > 常规 中允许。",
     "macOS todavía no deja que Cosquad Typing escriba en otras aplicaciones, así que el texto se ha copiado. Permítelo en ⚙ > General."),
    ("A password field protects the keyboard at the moment, so the text was copied instead.",
     "حقل كلمة مرور يحمي لوحة المفاتيح الآن، لذلك تم نسخ النص.", "密码框目前正在保护键盘，所以文本已改为复制。",
     "Un campo de contraseña protege el teclado en este momento, así que el texto se ha copiado."),
    ("macOS doesn't let Cosquad Typing use the microphone. Allow it in the System Settings: Privacy & Security > Microphone.",
     "لا يسمح macOS لتطبيق Cosquad Typing باستخدام الميكروفون. اسمح بذلك في إعدادات النظام: الخصوصية والأمن > الميكروفون.",
     "macOS 不允许 Cosquad Typing 使用麦克风。请在系统设置中允许：隐私与安全性 > 麦克风。",
     "macOS no deja que Cosquad Typing use el micrófono. Permítelo en Ajustes del Sistema: Privacidad y seguridad > Micrófono."),
    # on Wayland desktops
    ("Click in the box, then click the logo in the bar and speak. Click it again to finish.",
     "انقر داخل المربع، ثم انقر الشعار في الشريط وتكلم. انقره مرة أخرى للإنهاء.",
     "点击文本框，再点击工具条上的徽标并说话。再次点击即结束。",
     "Haz clic en el cuadro, luego en el logo de la barra y habla. Haz clic otra vez para terminar."),
    ("Speak", "التحدث", "说话", "Hablar"),
    ("Allow", "السماح", "允许", "Permitir"),
    ("Your desktop asks two things: may Cosquad Typing use this shortcut, and may it type for you? Please allow both.",
     "سيسألك سطح المكتب عن أمرين: هل يستخدم التطبيق هذا الاختصار، وهل يكتب بدلًا منك؟ اسمح بالاثنين من فضلك.",
     "桌面会询问两件事：是否允许使用此快捷键，以及是否允许代你输入。请都允许。",
     "Tu escritorio pregunta dos cosas: si Cosquad Typing puede usar este atajo y si puede escribir por ti. Permite las dos."),
    ("The text will only be copied, because typing isn't allowed. You can change that in ⚙ > General.",
     "سيُنسخ النص فقط لأن الكتابة غير مسموحة. يمكنك تغيير ذلك في ⚙ > عام.",
     "由于不允许输入，文本只会被复制。可以在 ⚙ > 常规 中更改。",
     "El texto solo se copiará, porque no está permitido escribir. Puedes cambiarlo en ⚙ > General."),
    ("Typing isn't allowed, so the text was copied instead. You can change that in ⚙ > General.",
     "الكتابة غير مسموحة، لذلك نُسخ النص. يمكنك تغيير ذلك في ⚙ > عام.",
     "不允许输入，因此文本已改为复制。可以在 ⚙ > 常规 中更改。",
     "No está permitido escribir, así que el texto se ha copiado. Puedes cambiarlo en ⚙ > General."),
    ("Type into other apps", "الكتابة في التطبيقات الأخرى", "在其他应用中输入", "Escribir en otras aplicaciones"),
    ("Your desktop allows it.", "سطح المكتب يسمح بذلك.", "桌面已允许。", "Tu escritorio lo permite."),
    ("Not allowed yet: the text is only copied.", "غير مسموح بعد: يُنسخ النص فقط.", "尚未允许：文本只会被复制。",
     "Aún no está permitido: el texto solo se copia."),
    ("Your desktop takes shortcuts only in its own settings. Add this line there:",
     "سطح المكتب يقبل الاختصارات في إعداداته فقط. أضف هذا السطر هناك:",
     "桌面只在自己的设置中接受快捷键。请在那里添加这一行：",
     "Tu escritorio solo acepta atajos en su propia configuración. Añade allí esta línea:"),
    ("Change it in the keyboard settings of your desktop.", "غيّره في إعدادات لوحة المفاتيح لسطح المكتب.", "请在桌面的键盘设置中更改。",
     "Cámbialo en los ajustes de teclado de tu escritorio."),
    ("On this desktop, the text can only appear when you stop.", "على سطح المكتب هذا، يظهر النص فقط عندما تتوقف.",
     "在此桌面上，文字只能在你停止后出现。", "En este escritorio, el texto solo puede aparecer cuando terminas."),
    ("Not here: this desktop doesn't tell which app is in use.", "غير متاح هنا: سطح المكتب لا يُخبر أي تطبيق مستخدم.",
     "此处不可用：桌面不告知正在使用哪个应用。", "Aquí no: este escritorio no dice qué aplicación está en uso."),
    ("Copied. Paste it where you want it.", "تم النسخ. الصقه حيث تريد.", "已复制。请粘贴到需要的位置。", "Copiado. Pégalo donde quieras."),
    ("Your language is being downloaded: {percent}. One moment.", "يجري تنزيل لغتك: {percent}. لحظة من فضلك.", "正在下载你的语言：{percent}。请稍等。",
     "Se está descargando tu idioma: {percent}. Un momento."),
    ("Stopped after {minutes} minutes.", "توقف التسجيل بعد {minutes} دقائق.", "已在 {minutes} 分钟后停止。", "Detenido después de {minutes} minutos."),
    ("Stopped after {minutes} minutes. The text was copied: paste it where you want it.", "توقف التسجيل بعد {minutes} دقائق. تم نسخ النص: الصقه حيث تريد.",
     "已在 {minutes} 分钟后停止。文本已复制：请粘贴到需要的位置。", "Detenido después de {minutes} minutos. El texto se ha copiado: pégalo donde quieras."),
    ("Cancelled.", "تم الإلغاء.", "已取消。", "Cancelado."),
    ("Cancelled. The text from before you typed or clicked was left.", "تم الإلغاء. بقي النص الذي كُتب قبل أن تكتب أو تنقر.", "已取消。你打字或点击之前的文本已保留。",
     "Cancelado. Se ha dejado el texto anterior a tu clic o tecla."),
    ("You typed or clicked while speaking, so some words were not corrected. The correct text is in ⚙ > Recent texts.",
     "لقد كتبت أو نقرت أثناء الكلام، لذلك لم تُصحَّح بعض الكلمات. تجد النص الصحيح في ⚙ ثم «النصوص الأخيرة».",
     "你在说话时打字或点击了，所以有些词没有更正。正确的文本在 ⚙ >「最近的文本」中。",
     "Has escrito o hecho clic mientras hablabas y algunas palabras no se han corregido. El texto correcto está en ⚙ > Textos recientes."),
    ("This window was very slow, so words may be missing. The full text is in ⚙ > Recent texts.",
     "كانت هذه النافذة بطيئة جدًا، لذلك قد تنقص بعض الكلمات. تجد النص الكامل في ⚙ ثم «النصوص الأخيرة».", "这个窗口反应很慢，可能缺少一些词。完整文本在 ⚙ >「最近的文本」中。",
     "Esta ventana iba muy lenta y pueden faltar palabras. El texto completo está en ⚙ > Textos recientes."),
    ("This bar stays on top. Drag it where you like.", "يبقى هذا الشريط فوق النوافذ. اسحبه إلى حيث تريد.", "这个工具条始终在最前面。可以拖到任意位置。",
     "Esta barra se queda siempre encima. Arrástrala donde quieras."),

    # Shortcuts
    ("unknown key {key}", "المفتاح {key} غير معروف", "未知按键 {key}", "tecla desconocida: {key}"),
    ("no key given", "لم يُحدَّد مفتاح", "没有指定按键", "no se ha indicado ninguna tecla"),
    ("{shortcut} is needed for typing", "{shortcut} مطلوب للكتابة", "{shortcut} 是打字需要的键", "{shortcut} hace falta para escribir"),
    ("other apps need {shortcut}", "تطبيقات أخرى تحتاج {shortcut}", "其他应用需要 {shortcut}", "otras aplicaciones necesitan {shortcut}"),
    ("there is no {key} key", "لا يوجد مفتاح {key}", "没有 {key} 键", "no existe la tecla {key}"),
    ("another app uses it", "يستخدمه تطبيق آخر", "已被其他应用使用", "la usa otra aplicación"),
    ("No shortcut yet", "لا يوجد اختصار بعد", "还没有快捷键", "Aún no hay atajo"),
    ("Press the keys…", "اضغط المفاتيح…", "请按键…", "Pulsa las teclas…"),
    ("Press the new keys now, for example F9. Press Esc to keep the old ones.", "اضغط المفاتيح الجديدة الآن، مثل F9. اضغط Esc للإبقاء على القديمة.",
     "请按下新的快捷键，例如 F9。按 Esc 保留原来的。", "Pulsa ahora las teclas nuevas, por ejemplo F9. Pulsa Esc para dejar las de antes."),
    ("Can't use {shortcut}: {problem}. Try F9 or Ctrl+Shift+Space.", "لا يمكن استخدام {shortcut}: {problem}. جرّب F9 أو Ctrl+Shift+Space.",
     "无法使用 {shortcut}：{problem}。请试试 F9 或 Ctrl+Shift+Space。", "No se puede usar {shortcut}: {problem}. Prueba con F9 o Ctrl+Shift+Space."),
    ("✓ Saved. {shortcut} works now.", "✓ تم الحفظ. {shortcut} يعمل الآن.", "✓ 已保存。{shortcut} 现在可以使用。", "✓ Guardado. {shortcut} ya funciona."),

    # Page General
    ("Cosquad Typing settings", "إعدادات Cosquad Typing", "Cosquad Typing 设置", "Ajustes de Cosquad Typing"),
    ("Version {version}", "الإصدار {version}", "版本 {version}", "Versión {version}"),
    ("General", "عام", "常规", "General"),
    ("Your shortcut and language, and how the app looks.", "الاختصار واللغة وشكل التطبيق.", "快捷键、语言和应用外观。", "Tu atajo, tu idioma y el aspecto de la aplicación."),
    ("Shortcut", "الاختصار", "快捷键", "Atajo"),
    ("Hold it while you speak. Or tap it to start, and tap it again to finish.", "اضغطه باستمرار أثناء الكلام. أو اضغطه مرة للبدء ومرة أخرى للإنهاء.",
     "按住它说话。或者按一下开始，再按一下结束。", "Mantenlo pulsado mientras hablas. O púlsalo para empezar y otra vez para terminar."),
    ("Language to use", "اللغة المستخدمة", "使用的语言", "Idioma que se usa"),
    ("Language you speak", "اللغة التي تتكلمها", "你说的语言", "Idioma que hablas"),
    ("Add more", "إضافة المزيد", "添加更多", "Añadir más"),
    ("For short phrases, better choose it than leave it to Automatic.", "للجمل القصيرة، الأفضل أن تختارها بدلًا من «تلقائي».", "说短句时，最好自己选择，而不是用“自动”。",
     "Para frases cortas, es mejor elegirlo que dejarlo en Automático."),
    ("Language of the app", "لغة التطبيق", "应用的语言", "Idioma de la aplicación"),
    ("For the menus, settings and messages.", "للقوائم والإعدادات والرسائل.", "用于菜单、设置和消息。", "Para los menús, los ajustes y los mensajes."),
    ("Start when I log in", "التشغيل عند تسجيل الدخول", "登录时启动", "Abrir al iniciar sesión"),
    ("The app is ready as soon as you open your computer.", "يكون التطبيق جاهزًا فور فتح جهازك.", "打开电脑后应用立即可用。", "La aplicación está lista en cuanto abres el ordenador."),
    ("Whole bar", "الشريط كاملًا", "整个工具条", "Barra entera"),
    ("Nothing", "لا شيء", "不显示", "Nada"),
    ("When I'm not recording, show", "عندما لا أسجّل، أظهر", "不录音时显示", "Cuando no grabo, mostrar"),
    ("Click the icon next to the clock to hide or show it.", "انقر الأيقونة بجانب الساعة للإخفاء أو الإظهار.", "点击时钟旁边的图标可以隐藏或显示。",
     "Haz clic en el icono junto al reloj para ocultarla o mostrarla."),
    ("Click the icon in your panel to hide or show it.", "انقر الأيقونة في لوحة سطح المكتب للإخفاء أو الإظهار.", "点击面板上的图标可以隐藏或显示。",
     "Haz clic en el icono del panel para ocultarla o mostrarla."),
    ("Colours", "الألوان", "颜色", "Colores"),
    ("Automatic: as your desktop.", "تلقائي: مثل سطح المكتب.", "自动：与桌面一致。", "Automático: como tu escritorio."),
    ("Dark", "داكن", "深色", "Oscuro"),
    ("Light", "فاتح", "浅色", "Claro"),
    ("Couldn't change the start: {why}.", "تعذّر تغيير التشغيل التلقائي: {why}.", "无法更改启动设置：{why}。", "No se ha podido cambiar el inicio: {why}."),

    # Page Languages
    ("Languages", "اللغات", "语言", "Idiomas"),
    ("Add every language you speak. Each one is downloaded once and then works without internet.",
     "أضف كل لغة تتكلمها. تُنزَّل كل لغة مرة واحدة ثم تعمل بدون إنترنت.", "添加你说的每种语言。每种只需下载一次，之后无需联网。",
     "Añade todos los idiomas que hablas. Cada uno se descarga una vez y luego funciona sin internet."),
    ("Search: French, Français…", "بحث: الفرنسية، Français…", "搜索：法语、Français…", "Buscar: francés, Français…"),
    ("Search a language", "البحث عن لغة", "搜索语言", "Buscar un idioma"),
    ("Your languages", "لغاتك", "你的语言", "Tus idiomas"),
    ("Add a language", "إضافة لغة", "添加语言", "Añadir un idioma"),
    ("Automatic is most reliable with 2 or 3 languages. Each one also needs about 50 MB of memory.",
     "يعمل «تلقائي» بأفضل دقة مع لغتين أو ثلاث. وتحتاج كل لغة إلى نحو 50 MB من الذاكرة.", "“自动”在 2 到 3 种语言时最可靠。每种语言还需要约 50 MB 内存。",
     "Automático es más fiable con 2 o 3 idiomas. Cada uno necesita además unos 50 MB de memoria."),
    ("Not found. Cosquad Typing knows {count} languages: try the English name.", "لم يُعثر عليها. يعرف التطبيق {count} لغة: جرّب الاسم الإنجليزي.",
     "没有找到。Cosquad Typing 支持 {count} 种语言：请试试英文名称。", "No se ha encontrado. Cosquad Typing conoce {count} idiomas: prueba con el nombre en inglés."),
    ("Kind of {language}", "نوع {language}", "{language}的类型", "Variante de {language}"),
    ("Add {language}", "إضافة {language}", "添加{language}", "Añadir {language}"),
    ("Remove {language}", "إزالة {language}", "移除{language}", "Quitar {language}"),
    ("no download needed", "لا حاجة للتنزيل", "无需下载", "no hace falta descargar"),
    ("✓ Ready", "✓ جاهزة", "✓ 就绪", "✓ Listo"),
    ("Downloading… {percent} of {size} MB", "جارٍ التنزيل… {percent} من {size} MB", "正在下载… {size} MB 的 {percent}", "Descargando… {percent} de {size} MB"),
    ("Waiting for the other download…", "بانتظار التنزيل الآخر…", "正在等待另一个下载…", "Esperando a la otra descarga…"),
    ("Very good", "جيدة جدًا", "很好", "Muy bueno"),
    ("Good", "جيدة", "好", "Bueno"),
    ("Fair", "مقبولة", "一般", "Aceptable"),
    ("Basic", "أساسية", "基本", "Básico"),
    ("Not tested", "غير مختبرة", "未测试", "Sin probar"),
    ("In a test by the makers of the model, about {number} of 100 words were wrong.", "في اختبار أجراه صانعو النموذج، كان نحو {number} من كل 100 كلمة خطأ.",
     "在模型作者的测试中，每 100 个词约有 {number} 个错误。", "En una prueba de los creadores del modelo, unas {number} de cada 100 palabras eran incorrectas."),
    ("In a test by the makers of the model, about {number} of 100 characters were wrong.", "في اختبار أجراه صانعو النموذج، كان نحو {number} من كل 100 حرف خطأ.",
     "在模型作者的测试中，每 100 个字约有 {number} 个错误。", "En una prueba de los creadores del modelo, unos {number} de cada 100 caracteres eran incorrectos."),
    ("The makers of the model give no numbers for this language.", "لم ينشر صانعو النموذج اختبارًا لهذه اللغة.", "模型作者没有公布这种语言的测试结果。",
     "Los creadores del modelo no han publicado ninguna prueba de este idioma."),
    ("This language can't be loaded on this computer.", "لا يمكن تحميل هذه اللغة على هذا الجهاز.", "这台电脑无法加载这种语言。", "Este idioma no se puede cargar en este ordenador."),
    ("The disk is full: {size} MB are needed.", "القرص ممتلئ: يلزم {size} MB.", "磁盘已满：需要 {size} MB。", "El disco está lleno: hacen falta {size} MB."),
    ("Can't save it: {why}.", "تعذّر الحفظ: {why}.", "无法保存：{why}。", "No se puede guardar: {why}."),
    ("The download was damaged.", "وصل الملف تالفًا.", "下载的文件已损坏。", "La descarga llegó dañada."),
    ("This file isn't offered any more. Update Cosquad Typing.", "لم يعد هذا الملف متوفرًا. حدّث التطبيق.", "此文件已不再提供。请更新 Cosquad Typing。",
     "Este archivo ya no está disponible. Actualiza Cosquad Typing."),
    ("The connection was lost.", "انقطع الاتصال.", "连接已断开。", "Se ha perdido la conexión."),
    ("The server has a problem.", "توجد مشكلة في الخادم.", "服务器出现问题。", "El servidor tiene un problema."),
    ("No internet connection.", "لا يوجد اتصال بالإنترنت.", "没有网络连接。", "No hay conexión a internet."),
    ("{problem} Trying again soon.", "{problem} ستُعاد المحاولة قريبًا.", "{problem}稍后会重试。", "{problem} Se volverá a intentar pronto."),

    # Page Writing style
    ("Writing style", "أسلوب الكتابة", "输入方式", "Modo de escritura"),
    ("Choose when your words appear at the cursor.", "اختر متى تظهر كلماتك عند المؤشر.", "选择文字何时出现在光标处。", "Elige cuándo aparecen tus palabras en el cursor."),
    ("While I speak: careful", "أثناء الكلام: بدقة", "边说边写：稳妥", "Mientras hablo: con cuidado"),
    ("Words appear about 2 seconds after you say them. Few corrections.", "تظهر الكلمات بعد نحو ثانيتين من نطقها. تصحيحات قليلة.", "说出后约 2 秒出现。很少更正。",
     "Las palabras aparecen unos 2 segundos después de decirlas. Pocas correcciones."),
    ("Careful", "بدقة", "稳妥", "Con cuidado"),
    ("While I speak: fast", "أثناء الكلام: بسرعة", "边说边写：快速", "Mientras hablo: rápido"),
    ("Words appear at once. Many words are deleted and written again.", "تظهر الكلمات فورًا. تُحذف كلمات كثيرة وتُكتب من جديد.", "文字立即出现。很多词会被删除并重写。",
     "Las palabras aparecen al instante. Muchas se borran y se escriben de nuevo."),
    ("Fast", "بسرعة", "快速", "Rápido"),
    ("When I finish", "عند الانتهاء", "说完后", "Al terminar"),
    ("All the text appears when you stop. Nothing is ever deleted.", "يظهر النص كاملًا عندما تتوقف. لا يُحذف أي شيء.", "停止后一次写出全部文字。不会删除任何内容。",
     "Todo el texto aparece cuando terminas. Nunca se borra nada."),
    ("Recommended", "موصى به", "推荐", "Recomendado"),
    ("✓ In use", "✓ مستخدم", "✓ 使用中", "✓ En uso"),
    ("Example: you say “{said}”", "مثال: تقول «{said}»", "例如：你说“{said}”", "Ejemplo: dices «{said}»"),
    ("● speaking…", "● تتكلم…", "● 正在说话…", "● hablando…"),
    ("✓ you stopped", "✓ توقفت", "✓ 已停止", "✓ has terminado"),
    ("Write commands in terminals", "كتابة الأوامر في الطرفية", "在终端中输入命令", "Escribir comandos en terminales"),
    ("One sentence is written “list all files”, not “List all files.”", "تُكتب الجملة الواحدة هكذا: “list all files” وليس “List all files.”",
     "单个句子会写成“list all files”，而不是“List all files.”", "Una sola frase se escribe “list all files”, no “List all files.”"),

    # Page My words
    ("My words", "كلماتي", "我的词语", "Mis palabras"),
    ("Fix the words it often gets wrong. Write them once, and the app corrects them every time.",
     "صحّح الكلمات التي يخطئ فيها كثيرًا. اكتبها مرة واحدة وسيصححها التطبيق في كل مرة.", "更正经常出错的词。只需写一次，应用每次都会改正。",
     "Corrige las palabras en las que se equivoca a menudo. Escríbelas una vez y la aplicación las corregirá siempre."),
    ("Your last text. Select the wrong words in it:", "نصك الأخير. حدّد الكلمات الخاطئة فيه:", "你最近的文本。选中其中错误的词：", "Tu último texto. Selecciona las palabras incorrectas:"),
    ("It writes", "يكتب", "它写成", "Escribe"),
    ("I want", "أريد", "我想要", "Quiero"),
    ("Tip: click the first box, then hold {shortcut} and say it. You see exactly what the app writes.",
     "نصيحة: انقر المربع الأول، ثم اضغط {shortcut} باستمرار وانطقها. سترى ما يكتبه التطبيق بالضبط.", "提示：点击第一个框，然后按住 {shortcut} 说出来。你会看到应用写出的内容。",
     "Consejo: haz clic en el primer cuadro, mantén pulsado {shortcut} y dilo. Verás exactamente lo que escribe la aplicación."),
    ("Tip: click the first box, then click the logo in the bar and say it. You see exactly what the app writes.",
     "نصيحة: انقر المربع الأول، ثم انقر الشعار في الشريط وانطقها. سترى ما يكتبه التطبيق بالضبط.",
     "提示：点击第一个框，然后点击工具条上的徽标说出来。你会看到应用写出的内容。",
     "Consejo: haz clic en el primer cuadro, luego en el logo de la barra, y dilo. Verás exactamente lo que escribe la aplicación."),
    ("Your words: {count}", "كلماتك: {count}", "你的词语：{count}", "Tus palabras: {count}"),
    ("You have no words yet.", "لا توجد لديك كلمات بعد.", "你还没有词语。", "Aún no tienes palabras."),
    ("Write or say the wrong words in the first box.", "اكتب أو انطق الكلمات الخاطئة في المربع الأول.", "请在第一个框中输入或说出错误的词。",
     "Escribe o di las palabras incorrectas en el primer cuadro."),
    ("Now write what you want in the second box.", "والآن اكتب ما تريده في المربع الثاني.", "现在在第二个框中输入你想要的词。", "Ahora escribe lo que quieres en el segundo cuadro."),
    ("✓ Added. The app now writes {wanted}.", "✓ تمت الإضافة. يكتب التطبيق الآن {wanted}.", "✓ 已添加。应用现在会写 {wanted}。", "✓ Añadido. Ahora la aplicación escribe {wanted}."),
    ("Removed.", "تمت الإزالة.", "已移除。", "Quitado."),

    # Page Recent texts
    ("Recent texts", "النصوص الأخيرة", "最近的文本", "Textos recientes"),
    ("Your last {count} texts. They are never saved: the app forgets them when you quit.", "آخر {count} نصوص لك. لا تُحفظ أبدًا: ينساها التطبيق عند إنهائه.",
     "你最近的 {count} 条文本。它们不会被保存：退出后应用就会忘记。", "Tus últimos {count} textos. Nunca se guardan: la aplicación los olvida al salir."),
    ("Nothing yet. What you say appears here, so you can copy it again.", "لا شيء بعد. يظهر هنا ما تقوله لتتمكن من نسخه مرة أخرى.", "还没有内容。你说的话会出现在这里，方便再次复制。",
     "Todavía nada. Aquí aparece lo que dices, para que puedas volver a copiarlo."),

    # Welcome
    ("Welcome to Cosquad Typing", "مرحبًا بك في Cosquad Typing", "欢迎使用 Cosquad Typing", "Te damos la bienvenida a Cosquad Typing"),
    ("Try it", "جرّبه", "试一试", "Pruébalo"),
    ("Which languages do you speak?", "ما اللغات التي تتكلمها؟", "你说哪些语言？", "¿Qué idiomas hablas?"),
    ("Choose at least one. It is downloaded once. After that, everything works without internet, and your voice never leaves this computer.",
     "اختر لغة واحدة على الأقل. تُنزَّل مرة واحدة، وبعدها يعمل كل شيء بدون إنترنت، ولا يغادر صوتك هذا الجهاز أبدًا.",
     "至少选择一种。只需下载一次，之后无需联网，你的声音也不会离开这台电脑。",
     "Elige al menos uno. Se descarga una sola vez. Después todo funciona sin internet y tu voz nunca sale de este ordenador."),
    ("Say something", "قل شيئًا", "说点什么", "Di algo"),
    ("The bars should move while you speak. Nothing is recorded or saved here.", "يجب أن تتحرك الأعمدة أثناء كلامك. لا يُسجَّل أو يُحفظ شيء هنا.",
     "说话时条形应该会动。这里不会录音或保存任何内容。", "Las barras deberían moverse mientras hablas. Aquí no se graba ni se guarda nada."),
    ("Say your first sentence", "قل جملتك الأولى", "说出你的第一句话", "Di tu primera frase"),
    ("Click in the box, hold these keys while you speak, and let go to finish:", "انقر داخل المربع، واضغط هذه المفاتيح باستمرار أثناء الكلام، ثم اتركها للإنهاء:",
     "点击文本框，按住这些键说话，松开即结束：", "Haz clic en el cuadro, mantén pulsadas estas teclas mientras hablas y suéltalas para terminar:"),
    ("Your words appear here…", "تظهر كلماتك هنا…", "你的文字会出现在这里…", "Tus palabras aparecen aquí…"),
    ("Downloading your language: {percent}", "جارٍ تنزيل لغتك: {percent}", "正在下载你的语言：{percent}", "Descargando tu idioma: {percent}"),
    ("✓ Your language is ready.", "✓ لغتك جاهزة.", "✓ 你的语言已就绪。", "✓ Tu idioma está listo."),
    ("✓ It works! It writes like this in every app, wherever your cursor is.", "✓ يعمل! يكتب هكذا في كل تطبيق، حيثما كان المؤشر.",
     "✓ 成功了！在任何应用中，它都会在光标处这样输入。", "✓ ¡Funciona! Escribe así en cualquier aplicación, donde esté el cursor."),
    ("One moment: your language isn't ready yet.", "لحظة: لغتك ليست جاهزة بعد.", "请稍等：你的语言还没有准备好。", "Un momento: tu idioma aún no está listo."),
    ("Choose a language first: go back to step 1.", "اختر لغة أولًا: ارجع إلى الخطوة 1.", "请先选择语言：回到第 1 步。", "Primero elige un idioma: vuelve al paso 1."),
    ("For example: “This is my first sentence.”", "مثلًا: «هذه جملتي الأولى.»", "例如：“这是我的第一句话。”", "Por ejemplo: «Esta es mi primera frase.»"),
    ("Listening…", "أستمع…", "正在听…", "Escuchando…"),
    ("✓ Your microphone works.", "✓ الميكروفون يعمل.", "✓ 麦克风工作正常。", "✓ Tu micrófono funciona."),
    ("I hear nothing yet. Is the microphone connected and not muted? In a virtual machine, its sound card has to be connected too.",
     "لا أسمع شيئًا بعد. هل الميكروفون موصول وغير مكتوم؟ في الجهاز الافتراضي، يجب توصيل بطاقة الصوت أيضًا.",
     "还没有听到声音。麦克风已连接并且没有静音吗？在虚拟机中，还需要连接声卡。",
     "Todavía no oigo nada. ¿El micrófono está conectado y sin silenciar? En una máquina virtual, su tarjeta de sonido también tiene que estar conectada."),
    ("The microphone stopped.", "توقف الميكروفون.", "麦克风已停止。", "El micrófono se ha detenido."),

    # Variants of languages
    ("Standard", "الفصحى", "标准", "Estándar"),
    ("Egyptian", "المصرية", "埃及", "Egipcio"),
    ("Levantine", "الشامية", "黎凡特", "Levantino"),
    ("Gulf", "الخليجية", "海湾", "Del Golfo"),
    ("Iraqi", "العراقية", "伊拉克", "Iraquí"),
    ("Moroccan", "المغربية", "摩洛哥", "Marroquí"),
    ("Algerian", "الجزائرية", "阿尔及利亚", "Argelino"),
    ("Tunisian", "التونسية", "突尼斯", "Tunecino"),
    ("Libyan", "الليبية", "利比亚", "Libio"),
    ("Sudanese", "السودانية", "苏丹", "Sudanés"),
    ("Yemeni", "اليمنية", "也门", "Yemení"),
    ("Mauritanian", "الموريتانية", "毛里塔尼亚", "Mauritano"),
    ("Simplified", "المبسطة", "简体", "Simplificado"),
    ("Traditional", "التقليدية", "繁体", "Tradicional"),
    ("Kanji and kana", "كانجي وكانا", "汉字和假名", "Kanji y kana"),
    ("Hiragana", "هيراغانا", "平假名", "Hiragana"),
    ("Katakana", "كاتاكانا", "片假名", "Katakana"),
    ("Kurmanji", "الكرمانجية", "库尔曼吉", "Kurmanji"),
    ("Sorani", "السورانية", "索拉尼", "Sorani"),
    ("Bokmål", "بوكمول", "书面语", "Bokmål"),
    ("Nynorsk", "نينورسك", "新挪威语", "Nynorsk"),
    ("Cyrillic", "السيريلية", "西里尔字母", "Cirílico"),
    ("Latin", "اللاتينية", "拉丁字母", "Latino"),
    ("Mixed with Russian", "ممزوجة بالروسية", "混合俄语", "Mezclado con ruso"),
)

# The names of the languages that can be spoken, by their codes.
CODES = ("af sq am ar hy as az ba be bn bs bg my yue zh hr cs da nl en et fi fr ka de el gu he hi hu is id it ja kn kk km ko ku ky lo lv lt "
         "mk ms ml mr mn no or fa pl pt pa ro ru sr si sk sl es sv tg ta tt te th tr tk uk ur uz vi").split()
SPOKEN = {
    "ar": "الأفريكانية الألبانية الأمهرية العربية الأرمنية الآسامية الأذربيجانية الباشكيرية البيلاروسية البنغالية البوسنية البلغارية البورمية "
          "الكانتونية الصينية الكرواتية التشيكية الدنماركية الهولندية الإنجليزية الإستونية الفنلندية الفرنسية الجورجية الألمانية اليونانية "
          "الغوجاراتية العبرية الهندية المجرية الآيسلندية الإندونيسية الإيطالية اليابانية الكانادية الكازاخية الخميرية الكورية الكردية القيرغيزية "
          "اللاوية اللاتفية الليتوانية المقدونية الماليزية المالايالامية الماراثية المنغولية النرويجية الأورية الفارسية البولندية البرتغالية "
          "البنجابية الرومانية الروسية الصربية السنهالية السلوفاكية السلوفينية الإسبانية السويدية الطاجيكية التاميلية التترية التيلوغوية "
          "التايلاندية التركية التركمانية الأوكرانية الأردية الأوزبكية الفيتنامية",
    "zh": "南非荷兰语 阿尔巴尼亚语 阿姆哈拉语 阿拉伯语 亚美尼亚语 阿萨姆语 阿塞拜疆语 巴什基尔语 白俄罗斯语 孟加拉语 波斯尼亚语 保加利亚语 缅甸语 "
          "粤语 中文 克罗地亚语 捷克语 丹麦语 荷兰语 英语 爱沙尼亚语 芬兰语 法语 格鲁吉亚语 德语 希腊语 "
          "古吉拉特语 希伯来语 印地语 匈牙利语 冰岛语 印度尼西亚语 意大利语 日语 卡纳达语 哈萨克语 高棉语 韩语 库尔德语 吉尔吉斯语 "
          "老挝语 拉脱维亚语 立陶宛语 马其顿语 马来语 马拉雅拉姆语 马拉地语 蒙古语 挪威语 奥里亚语 波斯语 波兰语 葡萄牙语 "
          "旁遮普语 罗马尼亚语 俄语 塞尔维亚语 僧伽罗语 斯洛伐克语 斯洛文尼亚语 西班牙语 瑞典语 塔吉克语 泰米尔语 鞑靼语 泰卢固语 "
          "泰语 土耳其语 土库曼语 乌克兰语 乌尔都语 乌兹别克语 越南语",
    "es": "Afrikáans Albanés Amárico Árabe Armenio Asamés Azerbaiyano Baskir Bielorruso Bengalí Bosnio Búlgaro Birmano "
          "Cantonés Chino Croata Checo Danés Neerlandés Inglés Estonio Finés Francés Georgiano Alemán Griego "
          "Guyaratí Hebreo Hindi Húngaro Islandés Indonesio Italiano Japonés Canarés Kazajo Jemer Coreano Kurdo Kirguís "
          "Lao Letón Lituano Macedonio Malayo Malayalam Maratí Mongol Noruego Oriya Persa Polaco Portugués "
          "Panyabí Rumano Ruso Serbio Cingalés Eslovaco Esloveno Español Sueco Tayiko Tamil Tártaro Telugu "
          "Tailandés Turco Turcomano Ucraniano Urdu Uzbeko Vietnamita",
}
SPOKEN = {ui: dict(zip(CODES, names.split(), strict=True)) for ui, names in SPOKEN.items()}

# On the page Writing style: how each style writes the same words, step by step. The speaker stops at step 8.
EXAMPLES = {
    "en": {
        "said": "restart the web server",
        "careful": ["", "", "", "", "restart", "restart", "restart the", "restart the web", "restart the web", "restart the web server"],
        "fast": ["", "we", "restart", "restart their", "restart the wet", "restart the web", "restart the web serve", "restart the web server"]},
    "ar": {
        "said": "أعد تشغيل خادم الويب",
        "careful": ["", "", "", "", "أعد", "أعد", "أعد تشغيل", "أعد تشغيل خادم", "أعد تشغيل خادم", "أعد تشغيل خادم الويب"],
        "fast": ["", "عد", "أعد", "أعد تشكيل", "أعد تشغيل", "أعد تشغيل قادم", "أعد تشغيل خادم الوي", "أعد تشغيل خادم الويب"]},
    "zh": {
        "said": "重启网页服务器",
        "careful": ["", "", "", "", "重启", "重启", "重启网页", "重启网页", "重启网页服务", "重启网页服务器"],
        "fast": ["", "从", "重启", "重启往", "重启网页", "重启网页服", "重启网页服务", "重启网页服务器"]},
    "es": {
        "said": "reinicia el servidor web",
        "careful": ["", "", "", "", "reinicia", "reinicia", "reinicia el", "reinicia el servidor", "reinicia el servidor", "reinicia el servidor web"],
        "fast": ["", "re", "reinicia", "reinicia el", "reinicia el ser", "reinicia el servir", "reinicia el servidor we", "reinicia el servidor web"]},
}


class Texts(QObject):
    """The language of the app: "auto" follows the system."""

    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.choice = self.lang = "en"
        self.table = {}

    @staticmethod
    def of_system():
        for name in QLocale.system().uiLanguages():
            if name[:2] in NAMES:
                return name[:2]
        return "en"

    def choose(self, choice):
        """The app starts in English until this is called."""
        self.choice = choice if choice in NAMES else "auto"
        lang = self.of_system() if self.choice == "auto" else choice
        if lang != self.lang:
            self.lang = lang
            column = list(NAMES).index(lang)
            self.table = {row[0]: row[column] for row in TEXTS} if column else {}
            self.changed.emit()

    @property
    def direction(self):
        return Qt.LayoutDirection.RightToLeft if self.lang == "ar" else Qt.LayoutDirection.LeftToRight

    def language(self, language):
        """The name of a language that can be spoken."""
        return SPOKEN.get(self.lang, {}).get(language.base, language.name)

    def sorted(self, languages):
        """By name, as a dictionary of the app's language would have them."""
        collator = QCollator(QLocale(self.lang))
        return sorted(languages, key=lambda language: collator.sortKey(self.language(language)))


texts = Texts()


def tr(text, **values):
    """The text in the app's language, with its {values}."""
    text = texts.table.get(text, text)
    if values:
        if texts.lang == "ar":  # keeps "Ctrl+Shift+Space" in its own order inside a sentence from right to left
            values = {name: f"\u2068{value}\u2069" for name, value in values.items()}
        text = text.format(**values)
    return text


def later(text):
    """Marks a text that is translated where it is shown."""
    return text
