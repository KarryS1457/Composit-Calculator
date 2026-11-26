import math
import sys
import threading
import tkinter as tk
from tkinter import messagebox

from PIL import Image, ImageTk

from core import calc_log, changelog, data, dxf_contour, dxf_cut, updater
from core import calculations as calc
from core.logger import log
from ui import dnd
from ui.menu import MainMenu
from ui.tab_dxf_contour import TabDxfContour
from ui.tab_lathe import TabLathe
from ui.tab_lathe_otp import TabLatheOtp
from ui.tab_norms import TabNorms
from ui.tab_plasma import TabPlasma
from ui.tab_plasma_dxf import TabPlasmaDxf
from ui.tab_weld import TabWeld
from ui.whatsnew import WhatsNew

# Добавь импорты для других табов, когда переделаешь их:
# from ui.tab_turning import TabTurning

class AppPresenter:
    def __init__(self, model, view):
        self.model = model
        self.view = view
        self.typed_buffer = ""
        self.current_screen = None

        # 1. Регистрируем валидацию и сохраняем её в self.vcmd
        # (%P — текст поля после правки, %W — само поле, %d — 1 при вставке,
        # %i — куда вставляют, %S — что вставляют)
        self.vcmd = (self.view.register(self._validate_entry),
                     '%P', '%W', '%d', '%i', '%S')
       
        # Передаем её во View
        self.view.set_vcmd(self.vcmd)

        # 2. Подписываемся на глобальные клавиши
        self.view.bind_all("<Key>", self._handle_keypress)

    def _validate_entry(self, proposed, widget_name, action, index, inserted):
        """Проверка ввода в числовые поля всех экранов.

        Запятую принимаем как десятичный разделитель и сразу меняем на точку.
        Раньше поле ее просто не пропускало, и "2,5" молча превращалось в
        "25": запятая отбрасывалась, а следующая цифра вставала вплотную. При
        русской раскладке точка на цифровом блоке клавиатуры печатает именно
        запятую, так что ошибка в десять раз была делом одного нажатия.

        Менять текст поля прямо внутри проверки нельзя (Tk после этого
        отключает проверку у поля), поэтому запятую отклоняем, а точку
        вставляем на то же место сразу после — эта вставка проходит проверку
        обычным порядком."""
        if action == "1" and "," in inserted:
            self.view.after_idle(self._insert_later, widget_name, index,
                                 inserted.replace(",", "."))
            return False
        return self.model.validate_numeric(proposed)

    def _insert_later(self, widget_name, index, text):
        try:
            self.view.nametowidget(widget_name).insert(int(index), text)
        except (KeyError, ValueError, tk.TclError):
            pass  # поле уже закрыто (ушли с экрана) — вставлять некуда

    def start(self):
        """Запуск приложения"""
        self.show_main_menu()
        self._enable_file_drop()
        self._check_updates_in_background()
        # Список изменений показываем с задержкой, чтобы главное окно успело
        # отрисоваться и окно "Что нового" встало по его центру
        self.view.after(400, self._show_whatsnew)
        self.view.mainloop()

    def _show_whatsnew(self):
        """Один раз после обновления показывает, что изменилось.

        Любая ошибка здесь гасится: список изменений не должен мешать
        работать с программой."""
        try:
            entries = changelog.pending_entries()
            if entries:
                WhatsNew(self.view, entries, updater.VERSION)
                log.info(f"Показан список изменений для версии {updater.VERSION}")
            changelog.set_seen_version()
        except Exception as e:
            log.warning(f"Не удалось показать список изменений: {e}")

    # --- АВТООБНОВЛЕНИЕ ---

    def _check_updates_in_background(self):
        """Проверяет сетевую папку обновлений в фоновом потоке,
        чтобы не тормозить запуск"""
        def worker():
            info = updater.check_for_update()
            if info:
                # Все обращения к Tkinter — только из главного потока
                self.view.after(0, lambda: self._offer_update(info))
        threading.Thread(target=worker, daemon=True).start()

    def _offer_update(self, info):
        if not messagebox.askyesno(
                "Доступно обновление",
                f"Вышла новая версия программы: {info['version']}\n"
                f"Текущая версия: {updater.VERSION}\n\n"
                f"Установить обновление сейчас?"):
            return

        # В режиме разработки (запуск из исходников) exe заменить нечего
        if not getattr(sys, 'frozen', False):
            messagebox.showinfo(
                "Обновление",
                f"Программа запущена не из exe — автообновление недоступно.\n"
                f"Новая версия лежит в папке:\n{updater.UPDATE_DIR}")
            return

        progress = tk.Toplevel(self.view)
        progress.title("Обновление")
        progress.geometry("320x90")
        progress.resizable(False, False)
        progress.transient(self.view)
        lbl = tk.Label(progress, text="Загрузка обновления...", font=("Arial", 11))
        lbl.pack(expand=True, pady=20)

        def set_progress(done, total):
            if total:
                self.view.after(0, lbl.config,
                                {"text": f"Загрузка обновления... {done * 100 // total}%"})

        def worker():
            try:
                new_exe = updater.download_update(info['exe_path'], set_progress)
                updater.apply_update(new_exe)
            except Exception as e:
                # Текст ошибки сохраняем в отдельную переменную: имя из
                # "except ... as e" удаляется на выходе из блока, а лямбда
                # выполняется позже (через view.after) — обращение к "e"
                # внутри нее упало бы с NameError.
                err = str(e)
                self.view.after(0, lambda: (
                    progress.destroy(),
                    self.view.show_error(f"Не удалось установить обновление: {err}")))
                return
            # Батник ждет закрытия программы, заменяет exe и перезапускает
            self.view.after(0, self.view.destroy)

        threading.Thread(target=worker, daemon=True).start()

    # --- НАВИГАЦИЯ ---

    def show_main_menu(self):
        """Переход в главное меню"""
        self.view.clear_screen()
        self.current_screen = MainMenu(self.view.container, self)
        self.current_screen.pack(fill="both", expand=True)

    def show_norms_editor(self):
        """Редактор норм (доступ по паролю внутри экрана)"""
        self.view.clear_screen()
        self.current_screen = TabNorms(self.view.container, self)
        self.current_screen.pack(fill="both", expand=True)

    def show_weld_tab(self):
        """Переход к расчету сварки"""
        self.view.clear_screen()
        self.current_screen = TabWeld(self.view.container, self)
        self.current_screen.pack(fill="both", expand=True)

    def show_plasma_tab(self):
        """Переход к расчету плазменной резки"""
        self.view.clear_screen()
        self.current_screen = TabPlasma(self.view.container, self)
        self.current_screen.pack(fill="both", expand=True)

    def show_plasma_dxf(self):
        """Переход к разбору DXF для плазменной резки"""
        self.view.clear_screen()
        self.current_screen = TabPlasmaDxf(self.view.container, self)
        self.current_screen.pack(fill="both", expand=True)

    def show_dxf_contour_tab(self):
        """Переход к анализу контуров DXF (общая длина линий)"""
        self.view.clear_screen()
        self.current_screen = TabDxfContour(self.view.container, self)
        self.current_screen.pack(fill="both", expand=True)

    # --- DXF ДЛЯ ПЛАЗМЫ ---

    def _enable_file_drop(self):
        """Файлы можно бросать в окно программы с любого экрана."""
        try:
            if not dnd.enable_file_drop(self.view, self.handle_dropped_files):
                log.warning("Перетаскивание файлов в окно не включилось")
        except Exception as e:
            # Без перетаскивания программа работает: файл можно выбрать кнопкой
            log.warning(f"Перетаскивание файлов недоступно: {e}")

    def handle_dropped_files(self, paths):
        """Файлы, брошенные в окно. Берем первый DXF и открываем его разбор
        (экран переключается сам, с какого бы экрана файл ни бросили).
        На экране анализа контуров файл разбирается там же, на остальных —
        открывается разбор для плазмы."""
        dxf = [p for p in paths if p.lower().endswith(".dxf")]
        if not dxf:
            self.view.show_error("Программа принимает только DXF-файлы.\n"
                                 "Перетащите чертеж детали в формате .dxf.")
            return
        note = (f"Брошено файлов: {len(paths)}. Разобран первый DXF.\n"
                if len(paths) > 1 else "")
        if isinstance(self.current_screen, TabDxfContour):
            self.handle_contour_file(dxf[0], note, reset_layer=True)
            return
        if not isinstance(self.current_screen, TabPlasmaDxf):
            self.show_plasma_dxf()
        self.handle_dxf_file(dxf[0], note)

    # --- АНАЛИЗ КОНТУРОВ DXF ---

    def handle_contour_file(self, path, note="", reset_layer=False):
        """Считает общую длину линий DXF на экране TabDxfContour.
        reset_layer — новый файл: считать по всем слоям, а не по слою,
        выбранному для прошлого файла."""
        screen = self.current_screen
        if reset_layer:
            screen.reset_layer()
        layer = screen.get_layer()
        self.view.config(cursor="watch")
        self.view.update_idletasks()
        try:
            r = dxf_contour.analyse(path, layer)
        except dxf_contour.DxfError as e:
            screen.clear_file()
            screen.show_results(f"{note}Ошибка загрузки:\n{e}", error=True)
            return
        except Exception as e:
            log.exception(f"Сбой анализа контуров DXF {path}")
            screen.clear_file()
            screen.show_results(f"{note}Ошибка загрузки:\nне удалось разобрать файл.\n{e}",
                                error=True)
            return
        finally:
            self.view.config(cursor="")

        text = note + self._format_contour(r)
        screen.show_file(path, r)
        screen.show_results(text)
        calc_log.log_calc("КОНТУРЫ DXF", f"Анализ контуров: {r['file']}",
                          {"файл": r["file"], "слой": r["layer"] or "все"}, text)

    @staticmethod
    def _format_contour(r):
        line = "─" * 36
        rows = [f"Файл: {r['file']}"]
        if r["layer"]:
            rows.append(f"Слой: {r['layer']}")
        rows += [
            line,
            f"Длина контура: {r['total']:.2f} мм",
            f"В метрах:      {r['total'] / 1000:.3f} м",
            line,
        ]
        for name, (count, length) in r["by_type"].items():
            rows.append(f"  {name} × {count} шт: {length:.2f} мм")
        if not r["layer"] and len(r["by_layer"]) > 1:
            rows.append("По слоям:")
            for lay, length in r["by_layer"].items():
                rows.append(f"  {lay}: {length:.2f} мм")
        for w in r["warnings"]:
            rows.append(f"ВНИМАНИЕ: {w}")
        return "\n".join(rows)

    def handle_dxf_file(self, path, note=""):
        """Разбирает DXF и показывает результат на экране TabPlasmaDxf."""
        screen = self.current_screen
        S = screen.get_thickness()
        self.view.config(cursor="watch")
        self.view.update_idletasks()
        try:
            r = dxf_cut.analyse(path, S)
        except dxf_cut.DxfError as e:
            screen.current_path = None
            screen.clear_part()
            screen.show_results(f"{note}ОШИБКА: {e}")
            return
        except Exception as e:
            log.exception(f"Сбой разбора DXF {path}")
            screen.current_path = None
            screen.clear_part()
            screen.show_results(f"{note}ОШИБКА: не удалось разобрать файл.\n{e}")
            return
        finally:
            self.view.config(cursor="")

        text = note + self._format_dxf(r)
        screen.show_results(text)
        screen.show_part(path, r)
        calc_log.log_calc("ПЛАЗМА", f"Деталь из DXF: {r['file']}",
                          {"файл": r["file"], "S": S}, text)

    @staticmethod
    def _format_dxf(r):
        line = "-" * 44
        rows = [
            f"Файл: {r['file']}",
            line,
            f"Длина реза:       {r['cut_len']:.1f} мм ({r['cut_len'] / 1000:.3f} м)",
            f"Врезок:           {r['pierces']}",
        ]
        outer_len = sum(c["len"] for c in r["outers"])
        n_out = len(r["outers"])
        rows.append(f"  наружный контур{' × ' + str(n_out) if n_out > 1 else ''}: {outer_len:.1f} мм")
        for d, n in r["round_holes"].items():
            rows.append(f"  отверстия Ø{d:g} × {n} шт: {math.pi * d * n:.1f} мм")
        if r["other_holes"]:
            rows.append(f"  фигурные вырезы × {len(r['other_holes'])} шт: "
                        f"{sum(c['len'] for c in r['other_holes']):.1f} мм")
        if r["opened"]:
            rows.append(f"  незамкнутые участки × {len(r['opened'])} шт: "
                        f"{sum(o['len'] for o in r['opened']):.1f} мм")
        rows += [
            f"Габарит детали:   {r['size'][0]:.1f} × {r['size'][1]:.1f} мм",
            f"Площадь детали:   {r['area'] / 1e6:.4f} м²",
        ]
        if r["mass"] is not None:
            rows.append(f"Масса (S={r['thickness']:g} мм): {r['mass']:.2f} кг")
        else:
            rows.append("Масса:            введите толщину листа S")
        rows.append(line)
        for w in r["warnings"]:
            rows.append(f"ВНИМАНИЕ: {w}")
        if r["skipped"]:
            rows.append("Не учтено: " + ", ".join(f"{k} — {v}" for k, v in r["skipped"].items()))
        rows.append("Время резки появится после ввода норм плазмы.")
        return "\n".join(rows)

    def show_lathe_menu(self):
        """Открывает список изделий для токарки"""
        self.view.clear_screen()
        self.current_screen = TabLathe(self.view.container, self)
        self.current_screen.pack(fill="both", expand=True)

    def show_lathe_detail(self, screen_class):
        """Открывает конкретный расчет (например, Фланец)"""
        self.view.clear_screen()
        self.current_screen = screen_class(self.view.container, self)
        self.current_screen.pack(fill="both", expand=True)

    def show_lathe_otp_menu(self):
        """Открывает список изделий для токарки отп"""
        self.view.clear_screen()
        self.current_screen = TabLatheOtp(self.view.container, self)
        self.current_screen.pack(fill="both", expand=True)

    def show_lathe_otp_detail(self, screen_class):
        """Открывает конкретный расчет"""
        self.view.clear_screen()
        self.current_screen = screen_class(self.view.container, self)
        self.current_screen.pack(fill="both", expand=True)

    # --- ЛОГИКА РАСЧЕТОВ ---

    def handle_weld_calculation(self, raw_data):
        """Метод, который вызывает TabWeld при нажатии 'РАССЧИТАТЬ'"""
        try:
            # Получаем коэффициенты из данных (слой Data)
            k_lp = [0.9, 1.0, 1.3][raw_data["lp_idx"]]
            k_pos = [1.0, 1.5, 2.0][raw_data["pos_idx"]]
            k_posture = [0.95, 1.0, 1.15][raw_data["posture_idx"]]

            # Вызываем расчетную логику (слой Calculations)
            result = calc.calculate_weld_logic(
                raw_data["gost"], raw_data["s"], raw_data["l_mm"], raw_data["m"],
                k_lp, k_pos, k_posture, data.WELD_DATA, data.CHAMFER_DATA
            )

            # Форматируем результат в красивый текст
            minutes = result["total_sec"] // 60
            seconds = result["total_sec"] % 60
           
            res_text = (
                f"РЕЗУЛЬТАТ (Шов {result['gost']}, S={result['s']:.1f}мм)\n"
                f"-----------------------------------\n"
                f"Подготовка: {result['prep']:.2f} мин\n"
                f"Снятие фасок: {result['chamfer']:.2f} мин\n"
                f"Время сварки: {result['weld']:.2f} мин\n"
                f"-----------------------------------\n"
                f"ОБЩАЯ НОРМА: {minutes} мин {seconds} сек"
            )

            if result["out_of_range"]:
                lo, hi = result["s_range"]
                res_text += (
                    f"\n\nВНИМАНИЕ: толщина S={result['s']:.1f}мм вне таблицы "
                    f"норм для шва {result['gost']} ({lo}-{hi}мм). "
                    f"Результат получен экстраполяцией и может быть неточным."
                )

            # Отправляем текст обратно во View для отображения
            self.current_screen.show_results(res_text)

            # Пишем расчет в журнал (с пошаговым ходом)
            calc_log.log_calc("СВАРКА", f"Шов {result['gost']}",
                              raw_data, res_text, steps=result.get('steps'))

        except Exception as e:
            self.view.show_error(f"Сбой расчета: {e}")

    @staticmethod
    def _validate_plasma(p):
        """Текст ошибки ввода для плазмы или None."""
        D, d, n = p["D"], p["d"], p["n"]
        holes, hole_d = p["holes"], p["hole_d"]
        missing = AppPresenter._missing_fields(
            lambda k: p.get(k, 0), [("D", "Внешний диаметр D"),
                                    ("S", "Толщина листа S")])
        if missing:
            return missing
        if d >= D:
            return ("ОШИБКА: Внутренний диаметр d не может быть больше\n"
                    "или равен внешнему диаметру D.")
        if n < 1 or n != int(n):
            return "ОШИБКА: Число сегментов — целое число от 1."
        if holes != int(holes):
            return "ОШИБКА: Количество отверстий — целое число."
        if holes > 0 and hole_d <= 0:
            return ("ОШИБКА: Задано количество отверстий, но не задан их диаметр.\n"
                    "Заполните оба поля или очистите оба.")
        if hole_d > 0 and holes <= 0:
            return ("ОШИБКА: Задан диаметр отверстия, но не задано их количество.\n"
                    "Заполните оба поля или очистите оба.")
        # Отверстие шире стенки кольца — почти всегда лишняя цифра
        if hole_d > 0 and hole_d >= (D - d) / 2:
            return (f"ОШИБКА: Диаметр отверстия ({hole_d:g} мм) не помещается\n"
                    f"в стенку кольца ({(D - d) / 2:g} мм).")
        return None

    def handle_plasma_calculation(self, raw_data):
        """Метод, который вызывает TabPlasma при нажатии 'РАССЧИТАТЬ'"""
        try:
            error = self._validate_plasma(raw_data)
            if error:
                self.current_screen.show_results(error)
                return

            r = calc.calculate_plasma(raw_data["D"], raw_data["d"], raw_data["S"],
                                      raw_data["n"], raw_data["holes"],
                                      raw_data["hole_d"])
            line = "-" * 40
            res_text = (
                f"ЦЕЛЬНОЕ КОЛЬЦО\n"
                f"Длина контура: {r['whole']:.2f} мм\n"
            )
            if r["holes_len"]:
                res_text += f"С отверстиями: {r['whole_total']:.2f} мм\n"
            res_text += f"Масса кольца: {r['mass']:.2f} кг\n"
            if r["segments"] > 1:
                res_text += (
                    f"{line}\n"
                    f"ИЗ {r['segments']} СЕГМЕНТОВ (припуск плазмы {r['allowance']:g} мм)\n"
                    f"Боковая сторона: {r['side']:.2f} мм\n"
                    f"Периметр сегмента: {r['seg_perimeter']:.2f} мм\n"
                )
                if r["holes_len"]:
                    res_text += f"С отверстиями: {r['seg_total']:.2f} мм\n"
                res_text += (
                    f"Масса сегмента: {r['seg_mass']:.2f} кг\n"
                    f"Длина сварочного шва: {r['weld_len']:.2f} мм\n"
                )
            res_text += (
                f"{line}\n"
                f"ИТОГО РЕЗА НА ИЗДЕЛИЕ: {r['part_total']:.2f} мм"
            )
            self.current_screen.show_results(res_text)

            calc_log.log_calc("ПЛАЗМА", "Кольцо/фланец из листа",
                              raw_data, res_text, steps=r["steps"])
        except Exception as e:
            self.view.show_error(f"Сбой расчета: {e}")

    def _format_time(self, seconds):
        """Вспомогательный метод для форматирования секунд в минуты и секунды"""
        minutes_float = seconds / 60
        m = int(seconds // 60)
        s = int(seconds % 60)
        return f"{seconds:.2f} сек. ({minutes_float:.2f} мин. или {m}м {s}с)"

    # Изделия ОТПиР: пары "диаметр + длина участка" и порядок диаметров.
    # У них своя геометрия, и наружный диаметр называется Dt (у оси — D).
    # chain: диаметры должны идти по НЕвозрастанию, нулевые пропускаются.
    _OTP_SHAPES = {
        "axle": {
            "outer": ("D", "Внешний диаметр D"),
            "pairs": [("Dc", "c", "Диаметр проточки Dc", "Длина проточки c"),
                      ("Dm", "m", "Диаметр проточки Dm", "Длина проточки m"),
                      ("Da", "a", "Диаметр дна канавы Da", "Ширина канавы a")],
            "chains": [[("D", "Внешний диаметр D"), ("Dc", "Проточка Dc"),
                        ("Dm", "Проточка Dm"), ("Da", "Дно канавы Da")]],
            "cones": [("Dk1", "dk1", "lk1", "Конус")],
        },
        "shaft": {
            "outer": ("Dt", "Внешний диаметр Dt"),
            "pairs": [("Dc1", "c1", "Диаметр проточки Dc1", "Длина проточки c1"),
                      ("Dm1", "m1", "Диаметр проточки Dm1", "Длина проточки m1"),
                      ("Dc2", "c2", "Диаметр проточки Dc2", "Длина проточки c2"),
                      ("Dm2", "m2", "Диаметр проточки Dm2", "Длина проточки m2"),
                      ("Da", "a", "Диаметр дна канавы Da", "Ширина канавы a")],
            "chains": [[("Dt", "Внешний диаметр Dt"), ("Dc1", "Проточка Dc1"),
                        ("Dm1", "Проточка Dm1"), ("Da", "Дно канавы Da")],
                       [("Dt", "Внешний диаметр Dt"), ("Dc2", "Проточка Dc2"),
                        ("Dm2", "Проточка Dm2")]],
            "cones": [("Dk1", "dk1", "lk1", "Конус 1"),
                      ("Dk2", "dk2", "lk2", "Конус 2")],
        },
        "bearinghousing": {
            "outer": ("Dt", "Внешний диаметр Dt"),
            "pairs": [("Dc", "c", "Диаметр проточки Dc", "Длина проточки c")],
            # расточки идут изнутри наружу: Dc меньше Dm, обе меньше наружного
            "chains": [[("Dt", "Внешний диаметр Dt"), ("Dm", "Расточка Dm"),
                        ("Dc", "Расточка Dc")]],
        },
    }
    _OTP_SHAPES["axle2"] = _OTP_SHAPES["axle"]

    def _validate_otp(self, item_type, f):
        """Проверка геометрии изделий ОТПиР.

        Раньше для них не работала ни одна проверка: общая функция смотрит на
        параметр D, а экраны вала и корпуса передают Dt. Из-за этого невозможная
        геометрия доходила до расчета и давала правдоподобное число или ровный
        ноль без единого предупреждения."""
        shape = self._OTP_SHAPES[item_type]
        outer_key, outer_name = shape["outer"]
        outer, D1, t, S = f(outer_key), f('D1'), f('t'), f('S')

        missing = self._missing_fields(f, [(outer_key, outer_name),
                                           ("t", "Толщина детали t"),
                                           ("S", "Толщина листа S")])
        if missing:
            return missing
        if D1 > 0 and outer > D1:
            return (f"ОШИБКА: «{outer_name}» не может быть больше внешнего "
                    f"диаметра заготовки (D1).")
        if S > 0 and t > S:
            return ("ОШИБКА: Габарит детали (t) не может быть больше "
                    "толщины заготовки (S).")

        # Половина заполненной пары — самая частая опечатка. Забытый диаметр
        # читается как ноль, и расчет снимает металл "до нулевого диаметра";
        # забытая длина, наоборот, молча выбрасывает участок из расчета.
        for d_key, l_key, d_name, l_name in shape["pairs"]:
            dv, lv = f(d_key), f(l_key)
            if dv > 0 and lv <= 0:
                return (f"ОШИБКА: Задан «{d_name}», но не задана «{l_name}». "
                        f"Заполните оба поля или очистите оба.")
            if lv > 0 and dv <= 0:
                return (f"ОШИБКА: Задана «{l_name}», но не задан «{d_name}». "
                        f"Заполните оба поля или очистите оба.")
            if dv > 0 and dv > outer:
                return (f"ОШИБКА: «{d_name}» не может быть больше «{outer_name}».")
            # Длина участка больше самой детали — опечатка (лишняя цифра).
            # У корпуса подшипника она к тому же давала отрицательную длину
            # второй расточки (t - c), которая считалась по модулю.
            if lv > t:
                return (f"ОШИБКА: «{l_name}» ({lv:g} мм) не может быть\n"
                        f"больше толщины детали t ({t:g} мм).")

        # Конус задается тройкой: больший диаметр, меньший, длина. Проверяем
        # так же, как пары, но с оглядкой на то, что меньший диаметр 0 —
        # это законный случай: конус, сведенный в точку (рабочий конус центра).
        for D_key, d_key, l_key, имя in shape.get("cones", []):
            Dv, dv, lv = f(D_key), f(d_key), f(l_key)
            if Dv <= 0 and dv <= 0 and lv <= 0:
                continue
            if Dv <= 0 or lv <= 0:
                return (f"ОШИБКА: у «{имя}» нужны больший диаметр и длина. "
                        f"Заполните оба поля или очистите весь конус.")
            if dv >= Dv:
                return (f"ОШИБКА: у «{имя}» меньший диаметр ({dv:g} мм) не может "
                        f"быть больше или равен большему ({Dv:g} мм).")
            if Dv > outer:
                return (f"ОШИБКА: больший диаметр «{имя}» ({Dv:g} мм) не может "
                        f"быть больше «{outer_name}» ({outer:g} мм).")
            if lv > t:
                return (f"ОШИБКА: длина «{имя}» ({lv:g} мм) не может быть\n"
                        f"больше толщины детали t ({t:g} мм).")

        for chain in shape["chains"]:
            prev_val, prev_name = None, None
            for key, name in chain:
                val = f(key)
                if val <= 0:
                    continue
                if prev_val is not None and val > prev_val:
                    return (f"ОШИБКА: «{name}» ({val:g} мм) не может быть больше "
                            f"«{prev_name}» ({prev_val:g} мм).")
                prev_val, prev_name = val, name
        return None

    @staticmethod
    def _missing_fields(f, required):
        """Текст ошибки про незаполненные обязательные поля или None.

        Без них расчет не останавливался, а выдавал правдоподобное число:
        с пустой толщиной листа S торцовка уходила в минус, наружное точение
        обнулялось, и фланец считался за 106 сек вместо ~1900. На пустом
        экране выходило "0.00 сек". По журналам так было 13 раз."""
        missing = [name for key, name in required if f(key) <= 0]
        if not missing:
            return None
        if len(missing) == 1:
            return f"ОШИБКА: Не заполнено поле «{missing[0]}»."
        return "ОШИБКА: Не заполнены поля:\n" + "\n".join(f"  - {m}" for m in missing)

    # Размеры табличных изделий, которые не могут выходить за пределы детали:
    # диаметры — за внешний диаметр D, размеры вдоль оси — за габарит t.
    # Такое значение — почти всегда лишняя цифра, и раньше оно проходило:
    # проточка Ø9000 у фланца Ø900 давала 15.5 часа, глубина a=60 при t=20 —
    # норму в 4.7 раза выше, а b больше t молча выбрасывала вторую проточку.
    # Здесь только размеры с однозначным смыслом на всех экранах; радиальные
    # глубины канавок (K, E, P) не трогаем — они могут быть больше t.
    _TABLE_DIAMETERS = [
        ("DM", "Диаметр проточки DM"),
        ("Dw", "Диаметр 2-й проточки Dw"),
        ("DW", "Диаметр проточки DW"),
        ("Dm1", "Внешний диаметр канавки Dм1"),
        ("dm2", "Внутренний диаметр канавки dм2"),
        ("Dk", "Диаметр канавы Dk"),
        ("Dc", "Внешний диаметр 2 Dc"),
        ("M", "Диаметр резьбы M"),
    ]
    _TABLE_LENGTHS = [
        ("a", "Глубина проточки a"),
        ("b", "Глубина 2-й проточки b"),
        ("c", "Высота проточки c"),
        ("L", "Длина резьбы L"),
        ("X", "Ширина канавы X"),
        ("Y", "Начало канавы Y"),
    ]

    def _validate_geometry(self, raw_data, item_type=None):
        """Проверка, что геометрия детали не превышает параметры заготовки."""
        def f(key):
            try:
                return float(raw_data.get(key, 0) or 0)
            except (ValueError, TypeError):
                return 0.0

        if item_type in self._OTP_SHAPES:
            return self._validate_otp(item_type, f)

        missing = self._missing_fields(f, [("D", "Внешний диаметр D"),
                                           ("t", "Габарит детали t"),
                                           ("S", "Толщина листа S")])
        if missing:
            return missing

        D, d, t = f('D'), f('d'), f('t')
        D1, D2, S = f('D1'), f('D2'), f('S')

        # Внутренний диаметр не может достать до наружного: у кольца тогда
        # не остается стенки, и расчет молча выдавал число по отрицательным
        # длинам. Проверяем до всех остальных сверок с заготовкой.
        if D > 0 and d > 0 and d >= D:
            return ("ОШИБКА: Внутренний диаметр детали (d) не может быть больше "
                    "или равен внешнему диаметру детали (D).")

        if D1 > 0 and D > D1:
            return ("ОШИБКА: Внешний диаметр детали (D) не может быть больше "
                    "внешнего диаметра заготовки (D1).")
        if S > 0 and t > S:
            return ("ОШИБКА: Габарит детали (t) не может быть больше "
                    "толщины заготовки (S).")
        if D2 > 0 and d > 0 and d < D2:
            return ("ОШИБКА: Внутренний диаметр детали (d) не может быть меньше "
                    "внутреннего диаметра заготовки (D2).")

        # Обе проточки растачиваются от внутреннего отверстия наружу, поэтому
        # их диаметры не могут быть меньше d. Проверяем только там, где деталь
        # вообще имеет внутренний диаметр: у втулки, круга и штифта d=0, и там
        # Dw означает совсем другое (диаметр наружной канавы).
        if d > 0:
            DM = f('DM')
            # экраны формующего фланца передают этот параметр как "DW"
            Dw = f('Dw') or f('DW')
            if DM > 0 and DM < d:
                return ("ОШИБКА: Диаметр проточки (Dm) не может быть меньше "
                        "внутреннего диаметра детали (d).")
            if Dw > 0 and Dw < d:
                return ("ОШИБКА: Диаметр 2-й проточки (Dw) не может быть меньше "
                        "внутреннего диаметра детали (d).")

        for key, name in self._TABLE_DIAMETERS:
            if f(key) > D:
                return (f"ОШИБКА: «{name}» ({f(key):g} мм) не может быть\n"
                        f"больше внешнего диаметра детали D ({D:g} мм).")
        for key, name in self._TABLE_LENGTHS:
            if f(key) > t:
                return (f"ОШИБКА: «{name}» ({f(key):g} мм) не может быть\n"
                        f"больше габарита детали t ({t:g} мм).")
        return None

    # Человекочитаемые названия изделий для журнала расчетов
    _ITEM_NAMES = {
        "swivel": "Фланец поворотный",
        "rotspher": "Фланец поворотный сферический",
        "compensator": "Фланец компенсатора",
        "forming": "Фланец формующий",
        "shell": "Обечайка",
        "circle": "Круг",
        "adapter": "Фланец переходной",
        "bushing": "Втулка",
        "threaded_bushing": "Втулка резьбовая",
        "weldring": "Кольцо приварное",
        "welding_flange": "Фланец приварной",
        "welding_tnf": "Фланец приварной ТНФ",
        "pin": "Штифт",
        "axle": "Ось",
        "axle2": "Ось",
        "shaft": "Вал",
        "bearinghousing": "Корпус подшипника",
    }

    def _process_turning_calculation(self, item_type, raw_data):
        """Единая логика для расчетов токарной обработки (обычной и ОТП)"""
        error = self._validate_geometry(raw_data, item_type)
        if error:
            self.current_screen.show_results(error)
            return

        # 1. Расчет на основном станке (определяется по готовому диаметру D, как в Excel)
        main_res = calc.calculate_lathe_time(item_type, raw_data)

        if not main_res.get('machine'):
            self.current_screen.show_results("ОШИБКА: Станок не найден.\n"
                                             "Проверьте внешний диаметр детали D.")
            return

        # Голый ноль нормой не показываем. При заполненных размерах он значит,
        # что обрабатывать нечего (в журналах есть обечайки с заготовкой,
        # заданной ровно по детали), либо что расчет отсек заведомо неверный
        # итог. В обоих случаях человеку нужно объяснение, а не "0.00 сек".
        if main_res['time_sec'] + main_res.get('thread_sec', 0) <= 0:
            self.current_screen.show_results(
                "ВНИМАНИЕ: Расчет дал нулевое время.\n"
                "При этих размерах обрабатывать нечего: обычно это значит,\n"
                "что заготовка задана равной детали (D1 = D, S = t).\n"
                "Если это не так, проверьте введенные размеры.")
            return

        thread_sec = main_res.get('thread_sec', 0)
        res_text = (
            f"ОСНОВНОЙ СТАНОК: {main_res['machine']}\n"
            f"Обороты (D): {main_res['rpm']} об/мин\n"
        )
        if thread_sec > 0:
            res_text += (
                f"Время токарной обработки: {self._format_time(main_res['time_sec'])}\n"
                f"Время обработки резьбы: {self._format_time(thread_sec)}\n"
            )
        res_text += (
            f"ВРЕМЯ ИТОГО: {self._format_time(main_res['time_sec'] + thread_sec)}\n"
            f"{'-'*40}\n"
        )

        # 2. Расчет для альтернативных станков: станок подходит, если у него
        # заданы подачи (в таблице норм) и есть обороты в диапазоне диаметра
        # ЗАГОТОВКИ — по нему же выбирается и основной станок, ведь в патрон
        # зажимается заготовка. D1 берем из расчета: он мог быть получен там
        # из припуска по толщине листа, а не введен на экране.
        D1 = float(main_res.get('blank_D1', 0) or raw_data.get('D1', 0) or 0)
        alt_machines = []
        for name, (diams, rpms) in data.TURNING_DATA.items():
            if name == main_res['machine']:
                continue
            feeds = data.FEEDRATE_DATA.get(name, [0, 0, 0, 0, 0])
            covered = [dm for dm, r in zip(diams, rpms) if r > 0]
            if feeds[2] > 0 and covered and min(covered) <= D1 <= max(covered):
                alt_machines.append(name)

        if alt_machines:
            res_text += "АЛЬТЕРНАТИВНЫЕ ВАРИАНТЫ:\n"
            for alt_machine in alt_machines:
                alt_res = calc.calculate_lathe_time(item_type, raw_data, force_machine=alt_machine)
                alt_total = alt_res['time_sec'] + alt_res.get('thread_sec', 0)
                res_text += f"- {alt_machine}: {self._format_time(alt_total)}\n"

        self.current_screen.show_results(res_text)

        # Пишем расчет в журнал (с пошаговым ходом основного станка)
        title = self._ITEM_NAMES.get(item_type, item_type)
        calc_log.log_calc("ТОКАРКА", f"{title} ({item_type})", raw_data, res_text,
                          steps=main_res.get('steps'))

    def handle_lathe_calculation(self, item_type, raw_data):
        """Обертка для расчета стандартной токарки"""
        try:
            self._process_turning_calculation(item_type, raw_data)
        except Exception as e:
            self.view.show_error(f"Сбой расчета: {e}")

    def handle_lathe_otp_calculation(self, item_type, raw_data):
        """Обертка для расчета токарки ОТП"""
        try:
            self._process_turning_calculation(item_type, raw_data)
        except Exception as e:
            self.view.show_error(f"Сбой расчета: {e}")

    # --- СЕКРЕТНАЯ ЛОГИКА (Пасхалка) ---
    def _handle_keypress(self, event):
        char = event.char.lower()
        if not char:
            return
       
        # Логика замены раскладки
        replacements = {'с': 'c', 'р': 'h', 'г': 'u'}
        char = replacements.get(char, char)
       
        # Обновляем буфер (используем длину кода из модели)
        code_len = len(self.model.secret_code)
        self.typed_buffer = (self.typed_buffer + char)[-code_len:]
       
        # Проверяем секрет через модель
        if self.model.check_secret(self.typed_buffer):
            self.animate_secret(10)

    def animate_secret(self, size):
        try:
            img_path = self.model.get_image_data("pics/chuu.jfif")
            if not img_path: return

            original = Image.open(img_path)
            if size <= 450:
                resample_mode = getattr(Image, 'Resampling', Image).LANCZOS
                resized = original.resize((size, size), resample_mode)
                photo = ImageTk.PhotoImage(resized)
               
                self.view.show_secret_image(photo)
                # Зацикливаем анимацию через View
                self.view.after(15, lambda: self.animate_secret(size + 25))
            else:
                self.view.after(3000, self.view.hide_secret_image)
                self.typed_buffer = ""
        except Exception as e:
            print(f"Ошибка анимации: {e}")