# =====================================================================
# ПЕРЕТАСКИВАНИЕ ФАЙЛОВ ИЗ ПРОВОДНИКА В ОКНО ПРОГРАММЫ (Windows)
#
# Tkinter сам не умеет принимать файлы. Используем штатный механизм
# Windows: окно объявляет, что принимает файлы (DragAcceptFiles), и при
# отпускании файла получает сообщение WM_DROPFILES со списком путей.
# Перехватываем его, подменив оконную процедуру главного окна, остальные
# сообщения отдаем Tk как есть.
#
# Внешних библиотек не нужно, поэтому со сборкой exe проблем нет. Окно
# регистрируется целиком: файл можно бросить на любое место в нем, на
# любом экране — Windows ищет принимающее окно вверх по родителям.
# =====================================================================
import ctypes
import sys
from ctypes import wintypes

WM_DROPFILES = 0x0233
GWLP_WNDPROC = -4

if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32")

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                                 wintypes.WPARAM, wintypes.LPARAM)

    # 64-битная Windows: SetWindowLongPtrW; в 32-битной ее роль играет
    # SetWindowLongW. Типы аргументов задаем явно — без них ctypes обрезает
    # указатели до 32 бит, и программа падает.
    _set_wndproc = getattr(_user32, "SetWindowLongPtrW", None) or _user32.SetWindowLongW
    _set_wndproc.restype = ctypes.c_void_p
    _set_wndproc.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
    _user32.CallWindowProcW.restype = LRESULT
    _user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT,
                                        wintypes.WPARAM, wintypes.LPARAM]
    _shell32.DragAcceptFiles.restype = None
    _shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
    _shell32.DragQueryFileW.restype = wintypes.UINT
    _shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT,
                                        wintypes.LPWSTR, wintypes.UINT]
    _shell32.DragFinish.restype = None
    _shell32.DragFinish.argtypes = [wintypes.HANDLE]


def _dropped_paths(hdrop):
    count = _shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
    paths = []
    for i in range(count):
        size = _shell32.DragQueryFileW(hdrop, i, None, 0) + 1
        buf = ctypes.create_unicode_buffer(size)
        _shell32.DragQueryFileW(hdrop, i, buf, size)
        paths.append(buf.value)
    _shell32.DragFinish(hdrop)
    return paths


# Как часто программа забирает брошенные файлы из очереди, мс. Глазом
# задержка не видна, а нагрузки никакой.
POLL_MS = 150


def enable_file_drop(window, on_files):
    """Разрешает бросать файлы в окно window (tk.Tk или Toplevel).

    on_files(список_путей) вызывается в главном потоке Tk обычным порядком,
    как обработчик кнопки. Возвращает True, если удалось включить."""
    if sys.platform != "win32":
        return False
    window.update_idletasks()
    hwnd = window.winfo_id()
    pending = []

    def proc(h, msg, wparam, lparam):
        # ВАЖНО: здесь нельзя вызывать ничего из Tkinter (after, event_generate
        # и т.п.). Оконная процедура срабатывает в тот момент, когда Tkinter
        # сам обрабатывает события и отпустил интерпретатор Python; вызов
        # Tkinter отсюда портит его внутреннее состояние, и на следующем
        # обработчике программа падает ("PyEval_RestoreThread ... GIL is
        # released"). Поэтому только складываем пути в список, а забирает их
        # poll() — по таймеру Tk, уже в обычном порядке.
        try:
            if msg == WM_DROPFILES:
                paths = _dropped_paths(wparam)
                if paths:
                    pending.append(paths)
                return 0
        except Exception:
            return 0
        return _user32.CallWindowProcW(old_proc, h, msg, wparam, lparam)

    def poll():
        while pending:
            on_files(pending.pop(0))
        try:
            window.after(POLL_MS, poll)
        except Exception:
            pass  # окно закрыто — опрашивать больше нечего

    callback = WNDPROC(proc)
    old_proc = _set_wndproc(hwnd, GWLP_WNDPROC, ctypes.cast(callback, ctypes.c_void_p).value)
    if not old_proc:
        return False
    _shell32.DragAcceptFiles(hwnd, True)
    # Держим ссылку на обработчик, пока живо окно: если сборщик мусора его
    # удалит, Windows вызовет уже освобожденную память и программа упадет.
    window._file_drop_callback = callback
    window.after(POLL_MS, poll)
    return True
