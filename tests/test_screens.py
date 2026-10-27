"""Тест экранов расчета: открыть из меню, заполнить поля, нажать «РАССЧИТАТЬ».

До этого теста экраны не нажимал ни один тест: код, который собирает поля в
параметры расчета, не выполнялся вовсе (на экранах токарки — 13-15% строк).
Здесь каждый экран токарки, ОТПиР и сварки проходит путь пользователя:
  - открывается кнопкой из меню, «← НАЗАД В МЕНЮ» возвращает к списку;
  - пустой экран — сообщение о незаполненных полях, а не число;
  - каждое поле уходит в расчет под тем параметром, который назван в его
    подписи, ни одно поле не теряется и два поля не пишут в один параметр;
  - пустое поле уходит в расчет нулем ("такого размера нет");
  - деталь, введенная по подписям полей, дает на экране ровно то, что дает
    расчет этой детали напрямую, и экран считает ее своим типом изделия;
  - Enter переводит на следующее поле, а в последнем считает так же, как кнопка;
  - сварка: коэффициенты, на которые умножает расчет, совпадают с числами
    в скобках в списках; все типы шва считаются; итог сходится со строками.

Ничего не пишет ни в журнал расчетов, ни в сетевую папку.
Запуск: python tests/test_screens.py
"""
import logging
import os
import re
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(errors="replace")   # в подписях есть «Ø», которого нет в cp1251

import tkinter as tk

from core import calc_log, data
from core import calculations as calc
from core.logger import log
from model import AppModel
from presenter import AppPresenter
from ui import tab_weld
from ui.menu import MainMenu
from ui.tab_lathe import TabLathe
from ui.tab_lathe_otp import TabLatheOtp
from ui.tab_weld import TabWeld
from view import MainView

calc_log.log_calc = lambda *a, **k: None   # тестовые расчеты в журнал не пишем
log.setLevel(logging.CRITICAL)             # сотни строк отладки заслоняют итог теста

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  OK   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {detail}")


view = MainView()
view.withdraw()
pres = AppPresenter(AppModel(), view)
errors = []                                  # окна "Сбой расчета"
view.show_error = errors.append
warnings = []                                # предупреждения экрана сварки
tab_weld.messagebox = types.SimpleNamespace(showwarning=lambda title, text: warnings.append(text))


def widgets(root):
    out = []
    for w in root.winfo_children():
        out += [w] + widgets(w)
    return out


def press(text):
    """Нажимает кнопку с этим текстом на текущем экране."""
    for w in widgets(pres.current_screen):
        if isinstance(w, tk.Button) and w.cget("text") == text:
            w.invoke()
            return
    raise AssertionError(f"на экране {type(pres.current_screen).__name__} нет кнопки «{text}»")


def open_screen(menu, item):
    pres.show_main_menu()
    press(menu)
    press(item)
    return pres.current_screen


def fields(screen):
    """Поля ввода экрана с подписями (подпись стоит прямо перед полем)."""
    out = []
    for e in widgets(screen):
        if type(e) is tk.Entry:
            siblings = e.master.winfo_children()
            out.append((siblings[siblings.index(e) - 1].cget("text"), e))
    return out


def result(screen):
    return screen.res_box.cget("text")


# В части подписей символ параметра набран русскими буквами (м, Х) —
# на экране они выглядят так же, как латинские
LOOKALIKE = {"Dм": "DM", "Dм1": "Dm1", "dм2": "dm2", "Х": "X"}


def named(label, key):
    """Подпись поля называет этот параметр расчета. «Угол фаски chN»
    называет angle_chN, а не chN."""
    tokens = {LOOKALIKE.get(w, w) for w in re.findall(r"\w+", label)}
    angle = label.startswith("Угол фаски")
    if key.startswith("angle_"):
        return angle and key[len("angle_"):] in tokens
    return not angle and key in tokens


def payload_of(screen):
    """Что экран передает в расчет при нажатии «РАССЧИТАТЬ»."""
    sent = []
    pres.handle_lathe_calculation = lambda item_type, p: sent.append((item_type, p))
    try:
        screen.btn_calc.invoke()
    finally:
        del pres.handle_lathe_calculation
    return sent[0] if sent else (None, {})


class Capture:
    text = ""

    def show_results(self, text):
        self.text = text


def direct(item_type, part):
    """Текст результата для той же детали, переданной в расчет напрямую."""
    screen, cap = pres.current_screen, Capture()
    pres.current_screen = cap
    try:
        pres._process_turning_calculation(item_type, dict(part))
    finally:
        pres.current_screen = screen
    return cap.text


def check_empty(screen):
    for _, e in fields(screen):
        e.delete(0, "end")
    screen.btn_calc.invoke()
    check("пустой экран — сообщение о незаполненных полях",
          result(screen).startswith("ОШИБКА: Не заполнены поля"), result(screen)[:80])


def check_wiring(screen):
    flds = fields(screen)
    fed, lost, wrong, not_zero = {}, [], [], set()
    for i, (label, e) in enumerate(flds):
        for _, other in flds:
            other.delete(0, "end")
        value = 1000 + i
        e.insert(0, str(value))
        _, p = payload_of(screen)
        keys = [k for k, v in p.items() if v == value]
        # остальные поля пустые — в расчет они должны уйти нулем ("размера нет")
        not_zero |= {k for k, v in p.items() if v and v != value and k not in FLAGS}
        if len(keys) != 1:
            lost.append(label)
            continue
        fed.setdefault(keys[0], []).append(label)
        if not named(label, keys[0]):
            wrong.append(f"«{label}» -> {keys[0]}")
    check(f"все {len(flds)} полей уходят в расчет", flds and not lost, lost)
    check("каждое поле уходит под параметром из своей подписи", not wrong, wrong)
    dup = {k: v for k, v in fed.items() if len(v) > 1}
    check("два поля не пишут в один параметр", not dup, dup)
    check("пустое поле уходит в расчет нулем", not not_zero, sorted(not_zero))


def check_enter(screen):
    """Enter в поле (кроме последнего) переводит на следующее поле и не считает."""
    moved, bad = [], []
    for e in screen.inputs:
        e.focus_set = lambda e=e: moved.append(e)
    for i, e in enumerate(screen.inputs[:-1]):
        moved.clear()
        screen.res_box.config(text="")
        screen.move_focus(types.SimpleNamespace(widget=e, keysym="Return"))
        if moved != [screen.inputs[i + 1]] or result(screen):
            bad.append(i + 1)
    check("Enter переводит на следующее поле и не считает раньше времени", not bad,
          f"поля №{bad}")


# Флажки экранов: параметр расчета -> текст флажка
FLAGS = {"th_pos": "Резьба внешняя (иначе внутренняя)", "insert_ring": "Кольцо закладное?"}


def fill(screen, part):
    """Вводит деталь в поля по их подписям. Возвращает ненайденные параметры."""
    flds, lost = fields(screen), []
    for _, e in flds:
        e.delete(0, "end")
    for key, value in part.items():
        if key in FLAGS:
            box = [w for w in widgets(screen)
                   if isinstance(w, tk.Checkbutton) and w.cget("text") == FLAGS[key]]
            if len(box) != 1:
                lost.append(key)
                continue
            view.setvar(str(box[0].cget("variable")), value)
            continue
        hits = [e for label, e in flds if named(label, key)]
        if len(hits) != 1:
            lost.append(key)
            continue
        hits[0].insert(0, f"{value:g}")
    return lost


def check_part(screen, item_type, part, anchor):
    lost = fill(screen, part)
    check("размеры детали введены по подписям полей", not lost, lost)
    sent_type, payload = payload_of(screen)
    check(f"экран считает деталь как «{item_type}»", sent_type == item_type, sent_type)
    # Пустые поля экран передает нулями — так же передаем и напрямую
    want = direct(item_type, {**dict.fromkeys(payload, 0), **part})
    screen.btn_calc.invoke()
    got = result(screen)
    check("на экране то же, что дает расчет этой детали напрямую",
          "ВРЕМЯ ИТОГО" in want and got == want,
          f"\n      экран:    {got[:150]!r}\n      напрямую: {want[:150]!r}")
    if anchor:
        check(f"ВРЕМЯ ИТОГО {anchor:.2f} сек", f"ВРЕМЯ ИТОГО: {anchor:.2f} сек" in got, got[:120])
    screen.res_box.config(text="")
    screen.move_focus(types.SimpleNamespace(widget=screen.inputs[-1]))
    check("Enter в последнем поле считает так же, как кнопка", result(screen) == want)


# Фланец приварной ЦХ273.32.30.003 — тот же, что в test_input_checks
FLANGE = dict(D=440, d=317, t=30, S=36, DM=370, a=5, Dw=330, b=17,
              ch1=3, angle_ch1=45, ch2=3, angle_ch2=45, ch3=10, angle_ch3=45)

# (кнопка в списке изделий, [(тип изделия, деталь, известное время или None)])
TURNING = [
    ("Фланец поворотный", [
        ("swivel", dict(D=335, d=220, t=30, S=36, D1=345, D2=210,
                        ch1=2, angle_ch1=45, ch2=2, angle_ch2=45), None),
        ("swivel", dict(D=335, d=220, t=30, S=36, D1=345, D2=210, insert_ring=1), None)]),
    ("Фланец поворотный сферический", [
        ("rotspher", dict(D=500, d=300, t=40, S=48, D1=510, D2=290, DM=350, RS=100,
                          RA=50, A1=15, ch1=2, angle_ch1=45, **{"as": 15}), None)]),
    ("Фланец компенсатора", [
        ("compensator", dict(D=500, d=300, t=20, S=26, D1=510, D2=290, Dm1=380, dm2=340,
                             K=15, E=8, ch1=2, angle_ch1=45), None)]),
    ("Фланец формующий", [
        ("forming", dict(D=600, d=400, t=40, S=48, D1=610, D2=390, DM=430, a=8, DW=420,
                         c=10, ch1=2, angle_ch1=45, ch4=1, angle_ch4=30), None)]),
    ("Обечайка", [
        ("shell", dict(D=351, d=183, t=13, S=17, D1=361, D2=173, ch1=2, angle_ch1=45), None)]),
    ("Круг", [
        ("circle", dict(D=200, t=30, S=36, D1=210, ch1=2, angle_ch1=45,
                        ch2=2, angle_ch2=45), None)]),
    ("Фланец переходной", [
        ("adapter", dict(D=400, d=250, t=40, S=48, D1=410, D2=240, DM=370, ch5=4,
                         angle_ch5=45, Dk=270, P=4, n=4, ch1=2, angle_ch1=45), None)]),
    ("Втулка", [
        ("bushing", dict(D=120, t=60, S=66, D1=130, D2=40, M=110, H=2, L=20, th_pos=1,
                         Dw=110, Dk=100, X=8, Y=10, a=6, ch1=2, angle_ch1=45,
                         ch3=1, angle_ch3=30), None),
        ("bushing", dict(D=120, t=60, S=66, D1=130, D2=40, M=50, H=2, L=20, th_pos=0), None)]),
    ("Втулка резьбовая", [
        ("threaded_bushing", dict(D=120, d=80, t=40, S=46, D1=130, D2=70, M=80, H=2, L=30,
                                  th_pos=0, ch1=2, angle_ch1=45), None),
        ("threaded_bushing", dict(D=120, d=80, t=40, S=46, D1=130, D2=70, M=120, H=2, L=30,
                                  th_pos=1), None)]),
    ("Кольцо приварное", [
        ("weldring", dict(D=440, d=317, t=30, S=36, D1=450, D2=305, DM=370, a=5, Dw=330,
                          b=17, ch1=3, angle_ch1=45), None)]),
    ("Фланец приварной", [("welding_flange", FLANGE, 1726.55)]),
    ("Фланец приварной ТНФ", [
        ("welding_tnf", dict(D=440, d=317, t=30, S=36, D1=450, D2=305, DM=370, a=5, b=17,
                             ch1=3, angle_ch1=45), None)]),
    ("Штифт", [
        ("pin", dict(D=60, Dc=40, t=80, S=86, D1=70, a=20, ch1=1, angle_ch1=45), None)]),
]

# Времена 1829.95 и 4421.74 — те же детали, что в test_otp_steps
OTP = [
    ("Ось", [
        ("axle", dict(D=150, t=400, S=410, Dc=145, c=100, Da=140, a=20), 1829.95),
        # со ступенью Dm/m экран сам выбирает расчет axle2
        ("axle2", dict(D=150, t=400, S=410, D1=160, Dc=120, c=100, Dm=110, m=40,
                       Dk1=100, dk1=60, lk1=40), None)]),
    ("Вал", [
        ("shaft", dict(Dt=200, t=500, S=510, Dc1=190, c1=100, Dm1=185, m1=50,
                       Da=180, a=10), 4421.74),
        ("shaft", dict(Dt=200, t=500, S=510, D1=210, Dc1=190, c1=100, Dc2=180, c2=80,
                       Dm2=170, m2=40, Dk1=150, dk1=100, lk1=60, Dk2=120, dk2=0,
                       lk2=30), None)]),
    ("Корпус подшипника", [
        ("bearinghousing", dict(Dt=400, t=80, S=90, D1=410, Dc=160, c=40, Dm=200), None)]),
]

n = 0
for section, menu, back_to, items in (
        ("Токарка", "ТОКАРНАЯ ОБРАБОТКА", TabLathe, TURNING),
        ("ОТПиР", "ТОКАРНАЯ ОБРАБОТКА ОТПиР", TabLatheOtp, OTP)):
    for item, parts in items:
        n += 1
        print(f"{n}. {section}: {item}")
        screen = open_screen(menu, item)
        check("экран открывается кнопкой из списка", hasattr(screen, "btn_calc"),
              type(screen).__name__)
        check_empty(screen)
        check_wiring(screen)
        check_enter(screen)
        for item_type, part, anchor in parts:
            check_part(open_screen(menu, item), item_type, part, anchor)
        press("← НАЗАД В МЕНЮ")
        check("«Назад» возвращает к списку изделий", isinstance(pres.current_screen, back_to),
              type(pres.current_screen).__name__)

n += 1
print(f"{n}. Сварка")
pres.show_main_menu()
press("СВАРКА")
w = pres.current_screen
check("экран открывается кнопкой из главного меню", isinstance(w, TabWeld), type(w).__name__)
f = dict(fields(w))
ent_s, ent_l, ent_m = f["Толщина S (мм):"], f["Длина L (мм):"], f["Масса M (кг):"]
DEFAULTS = (1, 0, 1)    # серийное, нижнее, стоя — как при открытии экрана


def weld(gost, s, l_mm, m, idx=DEFAULTS):
    w.combo_type.set(gost)
    for e, v in ((ent_s, s), (ent_l, l_mm), (ent_m, m)):
        e.delete(0, "end")
        e.insert(0, f"{v:g}")
    for combo, i in zip((w.combo_lp, w.combo_pos, w.combo_posture), idx):
        combo.current(i)
    w.btn_calc.invoke()
    return result(w)


def minutes(text, row):
    return float(re.search(rf"{row}: ([\d.]+) мин", text).group(1))


def total_sec(text):
    m, s = re.search(r"ОБЩАЯ НОРМА: (\d+) мин (\d+) сек", text).groups()
    return int(m) * 60 + int(s)


for e in (ent_s, ent_l, ent_m):
    e.delete(0, "end")
w.btn_calc.invoke()
check("пустые поля — предупреждение, расчета нет",
      warnings and result(w) == "Результат появится здесь", (warnings, result(w)[:60]))

real_weld = calc.calculate_weld_logic
used = []
calc.calculate_weld_logic = lambda *a: used.append(a[4:7]) or real_weld(*a)
try:
    for pos, (title, combo) in enumerate((("Тип производства", w.combo_lp),
                                          ("Положение", w.combo_pos),
                                          ("Поза сварщика", w.combo_posture))):
        bad = []
        for i, option in enumerate(combo.cget("values")):
            idx = list(DEFAULTS)
            idx[pos] = i
            weld("C17", 20, 1000, 10, idx)
            shown = float(re.search(r"\(([\d.]+)\)", option).group(1))
            if not used or used[-1][pos] != shown:
                bad.append(f"«{option}» -> ×{used[-1][pos] if used else '?'}")
        check(f"{title}: расчет умножает на число из скобок в списке", not bad, bad)
finally:
    calc.calculate_weld_logic = real_weld

bad = []
seams = w.combo_type.cget("values")
for gost in seams:
    th = data.WELD_DATA[gost][0]
    text = weld(gost, th[len(th) // 2], 1000, 10)
    if "ОБЩАЯ НОРМА" not in text or "ВНИМАНИЕ" in text or total_sec(text) <= 0:
        bad.append(gost)
check(f"все {len(seams)} типов шва из списка считаются", seams and not bad and not errors,
      (bad, errors))

text = weld("C17", 20, 2500, 30, (2, 1, 2))
parts = sum(minutes(text, r) for r in ("Подготовка", "Снятие фасок", "Время сварки"))
check("ОБЩАЯ НОРМА = сумма строк × коэффициент производства (1.3)",
      abs(total_sec(text) - parts * 1.3 * 60) <= 3, text)
one, two = minutes(weld("C17", 20, 1000, 10), "Время сварки"), minutes(weld("C17", 20, 2000, 10), "Время сварки")
check("вдвое длиннее шов — вдвое больше время сварки", abs(two - 2 * one) <= 0.02, (one, two))
check("шов C4 — без снятия фасок", minutes(weld("C4", 5, 1000, 10), "Снятие фасок") == 0)
check("шов C17 — со снятием фасок", minutes(weld("C17", 20, 1000, 10), "Снятие фасок") > 0)
light, heavy = minutes(weld("C4", 5, 1000, 14.99), "Подготовка"), minutes(weld("C4", 5, 1000, 15), "Подготовка")
check("до 15 кг без крана: подготовка 0.5 + 0.83 = 1.33 мин", light == 1.33, light)
check("от 15 кг с краном: подготовка 4 + 0.83 = 4.83 мин", heavy == 4.83, heavy)
check("толщина в таблице шва — без предупреждения", "ВНИМАНИЕ" not in weld("C4", 5, 1000, 10))
check("толщина вне таблицы шва — предупреждение",
      "ВНИМАНИЕ: толщина S=12.0мм вне таблицы" in weld("C4", 12, 1000, 10), result(w)[-120:])
want = weld("C17", 20, 1000, 10)
w.res_box.config(text="")
w.move_focus(types.SimpleNamespace(widget=ent_m, keysym="Return"))
check("Enter в последнем поле считает так же, как кнопка", result(w) == want)
moved = []
for e in w.inputs:
    e.focus_set = lambda e=e: moved.append(e)


def key(widget, keysym):
    """Куда ушел курсор и что показано после нажатия клавиши в поле."""
    moved.clear()
    w.res_box.config(text="")
    w.move_focus(types.SimpleNamespace(widget=widget, keysym=keysym))
    return moved[:], result(w)


check("Enter и ↓ переводят на следующее поле и не считают",
      key(ent_s, "Return") == ([ent_l], "") and key(ent_l, "Return") == ([ent_m], "")
      and key(ent_s, "Down") == ([ent_l], "") and key(ent_l, "Down") == ([ent_m], ""))
check("↑ переводит на предыдущее поле",
      key(ent_m, "Up") == ([ent_l], "") and key(ent_l, "Up") == ([ent_s], ""))
check("↓ в последнем поле и ↑ в первом ничего не делают",
      key(ent_m, "Down") == ([], "") and key(ent_s, "Up") == ([], ""))
press("← НАЗАД В МЕНЮ")
check("«Назад» возвращает в главное меню", isinstance(pres.current_screen, MainMenu),
      type(pres.current_screen).__name__)

print("Итог по всем экранам")
check("ни один расчет не закончился окном «Сбой расчета»", not errors, errors)
view.destroy()

print(f"\nИтого: пройдено {passed}, провалено {failed}")
sys.exit(1 if failed else 0)
