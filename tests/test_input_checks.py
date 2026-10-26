"""Тест проверки ввода (версия 1.2.4).

  - обязательные поля D, t, S (у ОТПиР — наружный диаметр, t, S);
  - размеры, выходящие за деталь: диаметры больше D, глубины больше t;
  - пояснение вместо "0.00 сек";
  - запятая в поле ввода становится точкой, а не пропадает;
  - version.json и файл изменений читаются и с BOM.

Ничего не пишет ни в журнал расчетов, ни в сетевую папку, ни в профиль.
Запуск: python tests/test_input_checks.py
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tkinter as tk

from core import calc_log, changelog, updater
from core import calculations as calc
from model import AppModel
from presenter import AppPresenter

calc_log.log_calc = lambda *a, **k: None   # тестовые расчеты в журнал не пишем

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  OK   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {detail}")


pres = AppPresenter.__new__(AppPresenter)
v = pres._validate_geometry

# Фланец приварной ЦХ273.32.30.003 (фаски 2x3х45 и 2x5х45 введены тремя полями)
FLANGE = dict(D=440, d=317, t=30, S=36, DM=370, a=5, Dw=330, b=17,
              ch1=3, angle_ch1=45, ch2=3, angle_ch2=45, ch3=10, angle_ch3=45)

print("1. Обязательные поля")
check("пустой экран отклонен", v({}, "welding_flange") is not None)
err = v({k: val for k, val in FLANGE.items() if k != "S"}, "welding_flange")
check("без S — ошибка про толщину листа", err and "Толщина листа S" in err, err)
err = v(dict(D=335), "swivel")
check("только D — названы оба пустых поля", err and "Габарит детали t" in err and "Толщина листа S" in err, err)
err = v(dict(Dt=200, S=510), "shaft")
check("вал без t — ошибка про толщину детали", err and "Толщина детали t" in err, err)
check("правильный фланец проходит", v(dict(FLANGE), "welding_flange") is None, v(dict(FLANGE), "welding_flange"))

print("2. Размеры за пределами детали")
err = v(dict(FLANGE, DM=9000), "welding_flange")
check("проточка DM больше D", err and "Диаметр проточки DM" in err, err)
err = v(dict(FLANGE, a=60), "welding_flange")
check("глубина a больше t", err and "Глубина проточки a" in err, err)
err = v(dict(FLANGE, b=40), "welding_flange")
check("глубина b больше t", err and "Глубина 2-й проточки b" in err, err)
check("a ровно t проходит", v(dict(FLANGE, a=30), "welding_flange") is None)
err = v(dict(D=120, d=80, t=40, S=46, M=800, H=2, L=30), "threaded_bushing")
check("резьба M больше D", err and "Диаметр резьбы M" in err, err)
err = v(dict(D=120, d=80, t=40, S=46, M=80, H=2, L=300), "threaded_bushing")
check("длина резьбы L больше t", err and "Длина резьбы L" in err, err)
err = v(dict(Dt=400, t=80, S=90, Dc=160, c=800, Dm=200), "bearinghousing")
check("корпус: длина проточки c больше t", err and "Длина проточки c" in err, err)
err = v(dict(D=150, t=400, S=410, Dc=120, c=100, Dk1=100, dk1=60, lk1=4000), "axle")
check("ось: длина конуса больше t", err and "Конус" in err, err)
check("правильная ось проходит",
      v(dict(D=150, t=400, S=410, Dc=120, c=100, Dk1=100, dk1=60, lk1=40), "axle") is None)
# Радиальная глубина канавки компенсатора может быть больше толщины — ее не трогаем
check("компенсатор с K больше t проходит",
      v(dict(D=500, d=300, t=20, S=26, Dm1=380, dm2=340, K=30, E=8), "compensator") is None)

print("3. Проверка ввода не меняет сам расчет")
# Ветка beta-interpolation: коэффициент вспомогательных работ интерполируется,
# поэтому норма отличается от main/beta (там 1726.55 сек — ступенькой). Этот
# фланец попадает в аномальную ячейку 0.91 (D1 400-499, S 29-38), отсюда рост.
before = calc.calculate_lathe_time("welding_flange", dict(FLANGE))["time_sec"]
check("фланец ЦХ273.32.30.003 по-прежнему 2488.98 сек", abs(before - 2488.98) < 0.01, f"{before:.2f}")

print("4. Пояснение вместо нуля")


class Screen:
    text = ""

    def show_results(self, text):
        Screen.text = text


pres.current_screen = Screen()
pres._process_turning_calculation("shell", dict(D=351, d=183, t=13, S=13, D1=351, D2=183))
check("заготовка равна детали — пояснение, а не 0.00 сек",
      Screen.text.startswith("ВНИМАНИЕ") and "0.00" not in Screen.text, Screen.text)
pres._process_turning_calculation("welding_flange", dict(FLANGE))
check("обычная деталь по-прежнему считается", "ВРЕМЯ ИТОГО: 2488.98" in Screen.text, Screen.text[:80])

print("5. Запятая в поле ввода")
root = tk.Tk()
root.withdraw()
real = AppPresenter.__new__(AppPresenter)
real.model, real.view = AppModel(), root
real.vcmd = (root.register(real._validate_entry), '%P', '%W', '%d', '%i', '%S')
e = tk.Entry(root, validate="key", validatecommand=real.vcmd)


def typed(chars, idle=True):
    e.delete(0, "end")
    for ch in chars:
        e.insert("insert", ch)
        if idle:
            root.update()
    root.update()
    return e.get()


check("«2,5» по символам -> 2.5", typed("2,5") == "2.5", typed("2,5"))
check("«2,5» быстрее, чем обновляется окно -> 2.5", typed("2,5", idle=False) == "2.5",
      typed("2,5", idle=False))
e.delete(0, "end"); e.insert(0, "12,75"); root.update()
check("вставка «12,75» целиком -> 12.75", e.get() == "12.75", e.get())
check("«1,5,» -> вторая запятая не проходит", typed("1,5,") == "1.5", typed("1,5,"))
check("буквы по-прежнему не проходят", typed("12abc") == "12", typed("12abc"))
check("минус по-прежнему не проходит", typed("-5") == "5", typed("-5"))
root.destroy()

print("6. Файлы с BOM")
tmp = tempfile.mkdtemp()
orig_dir = updater.UPDATE_DIR
try:
    with open(os.path.join(tmp, "cscalc.exe"), "wb") as f:
        f.write(b"x")
    with open(os.path.join(tmp, "version.json"), "wb") as f:
        f.write(b"\xef\xbb\xbf" + b'{"version": "9.9.9", "file": "cscalc.exe"}')
    updater.UPDATE_DIR = tmp
    info = updater.check_for_update()
    check("version.json с BOM — обновление видно", bool(info) and info["version"] == "9.9.9", info)

    log_path = os.path.join(tmp, "изменения.txt")
    with open(log_path, "wb") as f:
        f.write(b"\xef\xbb\xbf" + "## 9.9.9 — 01.01.2027\n# Раздел\n- пункт\n".encode("utf-8"))
    orig_path = changelog.changelog_path
    changelog.changelog_path = lambda: log_path
    try:
        entries = changelog.load()
    finally:
        changelog.changelog_path = orig_path
    check("файл изменений с BOM — первая версия не теряется",
          bool(entries) and entries[0][0] == "9.9.9", entries)
finally:
    updater.UPDATE_DIR = orig_dir
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\nИтого: пройдено {passed}, провалено {failed}")
sys.exit(1 if failed else 0)
