"""English / Russian UI text.  tr("English text", name=value) returns the text in the
current language; English strings are the keys, so a missing translation shows English."""
from __future__ import annotations

LANGUAGES = {"en": "English", "ru": "Русский"}
_lang = "en"


def set_language(code: str) -> None:
    global _lang
    _lang = code if code in LANGUAGES else "en"


def language() -> str:
    return _lang


def system_language() -> str:
    try:
        from PySide6.QtCore import QLocale
        return "ru" if QLocale.system().language() == QLocale.Russian else "en"
    except Exception:  # noqa: BLE001
        return "en"


def tr(text: str, **kw) -> str:
    out = RU.get(text, text) if _lang == "ru" else text
    return out.format(**kw) if kw else out


RU: dict[str, str] = {
    # ---- main window: sidebar
    "Settings": "Настройки",
    "HEADSETS": "ШЛЕМЫ",
    "Searching your network…\nOpen QuestCast in the headset.": "Поиск в вашей сети…\nОткройте QuestCast в шлеме.",
    "Connect by IP address…": "Подключиться по IP-адресу…",
    "Install the headset app (USB)…": "Установить приложение на шлем (USB)…",
    "Language": "Язык",
    # ---- welcome
    "See your Quest on this PC": "Ваш Quest на экране ПК",
    "Stream what you see in the headset to this computer, over Wi-Fi or a USB cable.":
        "Показывайте то, что видно в шлеме, на этом компьютере — по Wi-Fi или USB-кабелю.",
    "Install QuestCast on the headset": "Установите QuestCast на шлем",
    "One-time setup over a USB cable (Developer Mode needed).":
        "Один раз, через USB-кабель (нужен режим разработчика).",
    "Install headset app…": "Установить на шлем…",
    "Open QuestCast in the headset": "Откройте QuestCast в шлеме",
    "App Library → Unknown Sources → QuestCast. Allow screen sharing when asked. It shows a 4-digit code.":
        "Библиотека приложений → Неизвестные источники → QuestCast. Разрешите трансляцию экрана. "
        "Появится 4-значный код.",
    "Pick your headset on the left": "Выберите шлем слева",
    "Type the code from the headset. Both devices must be on the same Wi-Fi. With a USB cable plugged in you "
    "can also pick the USB entry – no code or app needed.":
        "Введите код из шлема. Оба устройства должны быть в одной сети Wi-Fi. Если подключён USB-кабель, "
        "можно выбрать пункт USB — без кода и без приложения.",
    # ---- device list
    "streaming here": "транслируется сюда",
    "busy": "занят",
    "Wireless · {host} · no app needed": "Беспроводное · {host} · без приложения",
    "USB cable · no app needed": "USB-кабель · без приложения",
    "Put the headset on and allow USB debugging": "Наденьте шлем и разрешите отладку по USB",
    "Allow USB debugging": "Разрешите отладку по USB",
    "Put the headset on and accept “Allow USB debugging” (tick “Always allow from this computer”).":
        "Наденьте шлем и подтвердите «Разрешить отладку по USB» (отметьте «Всегда разрешать с этого компьютера»).",
    # ---- toolbar
    "Left eye": "Левый глаз",
    "Right eye": "Правый глаз",
    "Both": "Оба",
    "Which eye's view to show": "Изображение какого глаза показывать",
    "Lens fix": "Без искажений",
    "Straighten the headset's fisheye picture": "Убрать «рыбий глаз» линз шлема",
    "Zoom (or use the mouse wheel on the picture)": "Масштаб (или колесо мыши на картинке)",
    "●  Record": "●  Запись",
    "■  Stop  {time}": "■  Стоп  {time}",
    "Save a screenshot": "Сохранить снимок экрана",
    "Fullscreen (F11 or double-click the picture)": "Во весь экран (F11 или двойной щелчок по картинке)",
    "Go wireless": "Перейти на Wi-Fi",
    "Switching…": "Переключение…",
    "Switch this USB headset to Wi-Fi, then unplug the cable. No headset app needed. After the headset "
    "restarts, plug in once more.":
        "Переключить шлем с USB на Wi-Fi, после чего кабель можно отключить. Приложение на шлеме не нужно. "
        "После перезагрузки шлема подключите кабель ещё раз.",
    "Disconnect": "Отключиться",
    # ---- status chip
    "●  Live  {fps} fps · {mbps} Mbit/s": "●  В эфире  {fps} к/с · {mbps} Мбит/с",
    "No picture – is the headset asleep? Put it on.": "Нет изображения — шлем спит? Наденьте его.",
    "Reconnecting…": "Переподключение…",
    "Connecting…": "Подключение…",
    "detecting view": "определяю вид",
    # ---- toasts / messages
    "Couldn't start recording: {error}": "Не удалось начать запись: {error}",
    "Recording saved: {path}": "Запись сохранена: {path}",
    "Screenshot saved: {path}": "Снимок сохранён: {path}",
    "Recording stopped: {error}": "Запись остановлена: {error}",
    "Wireless now – you can unplug the cable. After the headset restarts, plug it in once and press Go "
    "wireless again.":
        "Готово, теперь по Wi-Fi — кабель можно отключить. После перезагрузки шлема подключите кабель "
        "и снова нажмите «Перейти на Wi-Fi».",
    "Restart QuestCast now to switch the language?": "Перезапустить QuestCast, чтобы сменить язык?",
    # ---- code dialog
    "Connect to headset": "Подключение к шлему",
    "Connect to {name}": "Подключение к {name}",
    "Type the 4-digit code shown in the headset's QuestCast window.  ({host})":
        "Введите 4-значный код из окна QuestCast в шлеме.  ({host})",
    "Cancel": "Отмена",
    "Connect": "Подключить",
    # ---- host dialog
    "Connect by IP address": "Подключение по IP-адресу",
    "The IP is shown under the code in the headset's QuestCast window. Use this if the headset doesn't "
    "appear in the list automatically.":
        "IP-адрес показан под кодом в окне QuestCast в шлеме. Используйте этот способ, если шлем "
        "не появился в списке сам.",
    "e.g. 192.168.1.42": "например, 192.168.1.42",
    "Next": "Далее",
    # ---- install dialog
    "Install QuestCast on your headset": "Установка QuestCast на шлем",
    "Install the headset app": "Установка приложения на шлем",
    "One-time setup. You need Developer Mode on the headset (Meta Horizon phone app → Devices → your headset "
    "→ Headset settings → Developer Mode).":
        "Делается один раз. На шлеме нужен режим разработчика (приложение Meta Horizon на телефоне → "
        "Устройства → ваш шлем → Настройки шлема → Режим разработчика).",
    "1.  Connect the headset to this PC with a USB-C cable.\n2.  Put the headset on and accept “Allow USB "
    "debugging” (tick Always allow).\n3.  Pick it below and press Install.":
        "1.  Подключите шлем к этому ПК кабелем USB-C.\n2.  Наденьте шлем и подтвердите «Разрешить отладку "
        "по USB» (отметьте «Всегда разрешать»).\n3.  Выберите его ниже и нажмите «Установить».",
    "Refresh": "Обновить",
    "Close": "Закрыть",
    "Install": "Установить",
    "This installation is missing adb or the headset app package.":
        "В этой сборке нет adb или пакета приложения для шлема.",
    "Looking for USB headsets…": "Ищу шлемы на USB…",
    "put the headset on and accept “Allow USB debugging”": "наденьте шлем и подтвердите «Разрешить отладку по USB»",
    "Ready to install.": "Можно устанавливать.",
    "Accept the USB debugging prompt in the headset, then press Refresh.":
        "Подтвердите запрос отладки по USB в шлеме и нажмите «Обновить».",
    "No headset found over USB. Check the cable (it must carry data) and that Developer Mode is on, then "
    "press Refresh.":
        "Шлем по USB не найден. Проверьте кабель (он должен передавать данные) и что включён режим "
        "разработчика, затем нажмите «Обновить».",
    "Installing on {model}…": "Установка на {model}…",
    "Installed and opened! Put on the headset, allow screen sharing, and then pick the headset in QuestCast "
    "on this PC. You can unplug the cable now.":
        "Установлено и запущено! Наденьте шлем, разрешите трансляцию экрана и выберите шлем в QuestCast "
        "на этом ПК. Кабель можно отключить.",
    "Install failed: {error}": "Не удалось установить: {error}",
    # ---- settings dialog
    "QUALITY": "КАЧЕСТВО",
    "Smooth\n6 Mbit/s · 30 fps": "Плавно\n6 Мбит/с · 30 к/с",
    "Balanced\n12 Mbit/s · 60 fps": "Сбалансировано\n12 Мбит/с · 60 к/с",
    "Sharp\n24 Mbit/s · 60 fps": "Чётко\n24 Мбит/с · 60 к/с",
    "LENS CORRECTION  ·  {model}": "КОРРЕКЦИЯ ЛИНЗ  ·  {model}",
    "Straightens the fisheye look of the headset's raw picture. Adjust until straight lines (door frames, "
    "windows) look straight and level.":
        "Убирает эффект «рыбьего глаза» и наклон изображения шлема. Настройте так, чтобы прямые линии "
        "(дверные проёмы, окна) выглядели прямыми и ровными.",
    "Zoom (field of view)": "Масштаб (угол обзора)",
    "Correction strength": "Сила коррекции",
    "Fisheye ↔ flat": "Рыбий глаз ↔ плоско",
    "Eye rotation (tilt)": "Поворот изображения (наклон)",
    "Reset lens settings": "Сбросить настройки линз",
    "OTHER": "ПРОЧЕЕ",
    "Keep the headset display on when nobody wears it (USB only)":
        "Не выключать экран шлема, когда его не носят (только USB)",
    "Recordings & screenshots:": "Записи и снимки:",
    "Change…": "Изменить…",
    "Open log folder (for bug reports)": "Открыть папку с журналом (для отчётов об ошибках)",
    "Done": "Готово",
    "Folder for recordings": "Папка для записей",
    # ---- errors raised by the connection code
    "That code isn't right. Check the code shown in the headset.": "Неверный код. Проверьте код в шлеме.",
    "This headset is already streaming to another PC.": "Этот шлем уже транслирует на другой ПК.",
    "The headset refused the connection ({error}).": "Шлем отклонил подключение ({error}).",
    "Couldn't reach the headset at {host}. Is QuestCast open in the headset and are both on the same network?":
        "Не удаётся связаться со шлемом по адресу {host}. Открыт ли QuestCast в шлеме и находятся ли "
        "устройства в одной сети?",
    "The headset closed the connection.": "Шлем закрыл соединение.",
    "The headset refused to start video capture.": "Шлем отказался запускать захват видео.",
    "The capture server on the headset stopped during startup.": "Сервер захвата на шлеме остановился при запуске.",
    "Timed out starting capture on the headset.": "Не дождались запуска захвата на шлеме.",
    "adb is missing from this installation.": "В этой сборке нет adb.",
    "The USB capture server is missing from this installation.": "В этой сборке нет сервера захвата для USB.",
    "Couldn't read the headset's display size.": "Не удалось узнать размер экрана шлема.",
    "The headset isn't connected to Wi-Fi.": "Шлем не подключён к Wi-Fi.",
    "Couldn't reach the headset at {ip}. Make sure this PC is on the same network (guest networks often "
    "block devices from seeing each other).":
        "Не удаётся связаться со шлемом по адресу {ip}. Убедитесь, что ПК в той же сети (гостевые сети "
        "часто не дают устройствам видеть друг друга).",
    "Couldn't connect: {error}": "Не удалось подключиться: {error}",
}
