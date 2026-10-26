"""Тест расчета плазменной резки: сверка с разделом "Плазма" файла "Считай".

Пример из файла (лист "Считай", строки 14-49): кольцо Ø273 / Ø189.45 из листа
80 мм, 3 сегмента, 4 отверстия Ø18. Значения таблицы — то, что в ней
показано. Длины окружностей отверстий таблица считает через 3.14, мы — через
π, поэтому длины с отверстиями сверяются с допуском 0.15%.

Ничего не пишет ни в журнал расчетов, ни в сетевую папку.
Запуск: python tests/test_plasma.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import calc_log
from core import calculations as calc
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


def near(name, got, expected, tol=0.01):
    check(f"{name}: {expected:.2f}", abs(got - expected) <= tol, f"получено {got:.3f}")


def near_pct(name, got, expected, pct=0.15):
    check(f"{name}: {expected:.2f} (±{pct}%)",
          abs(got - expected) <= expected * pct / 100, f"получено {got:.3f}")


print("1. Сверка с примером из «Считай»")
r = calc.calculate_plasma(273, 189.45, 80, segments=3, holes=4, hole_d=18)
near("Боковая сторона (E28)", r["side"], 54.78)
near("Масса кольца, кг (E36)", r["mass"], 18.98)
near("Цельное из одного сегмента (E38)", r["whole"], 1452.83)
near("Периметр сегмента (E40)", r["seg_perimeter"], 593.83)
near("Длина сварочного шва (E42)", r["weld_len"], 164.33)
near("Масса сегмента, кг (E44)", r["seg_mass"], 6.33)
near_pct("Цельное с отверстиями (E47)", r["whole_total"], 1678.91)

print("2. Отверстия на сегмент делятся на число сегментов")
# В таблице (E49) — всегда на 4: при 4 сегментах результаты совпадают
r4 = calc.calculate_plasma(273, 189.45, 80, segments=4, holes=4, hole_d=18)
near_pct("4 сегмента: как в таблице, 1 отверстие на сегмент",
         r4["seg_total"], r4["seg_perimeter"] + 3.14 * 18)
near("3 сегмента: 4/3 отверстия на сегмент",
     r["seg_total"] - r["seg_perimeter"], 3.14159265 * 18 * 4 / 3)
near("на изделие: все сегменты и все отверстия",
     r["part_total"], 3 * r["seg_perimeter"] + r["holes_len"])

print("3. Припуск плазмы по толщине листа (ступенькой)")
for S, expected in [(10, 6), (20, 6), (20.5, 6), (21, 8), (30, 8), (31, 10),
                    (50, 10), (51, 13), (120, 13)]:
    check(f"S={S:g} -> {expected} мм", calc.plasma_allowance(S) == expected,
          calc.plasma_allowance(S))

print("4. Цельное кольцо")
r1 = calc.calculate_plasma(273, 189.45, 80)
check("1 сегмент: нет шва", r1["weld_len"] == 0)
near("1 сегмент: на изделие = цельное", r1["part_total"], r1["whole"])

print("5. Проверка ввода")
v = AppPresenter._validate_plasma
OK = dict(D=273, d=189.45, S=80, n=3, holes=4, hole_d=18)
check("правильный ввод проходит", v(dict(OK)) is None, v(dict(OK)))
err = v(dict(OK, D=0, S=0))
check("без D и S — названы оба поля",
      err and "Внешний диаметр D" in err and "Толщина листа S" in err, err)
check("d >= D отклонен", v(dict(OK, d=300)) is not None)
check("дробное число сегментов отклонено", v(dict(OK, n=2.5)) is not None)
check("0 сегментов отклонено", v(dict(OK, n=0)) is not None)
check("отверстия без диаметра отклонены", v(dict(OK, hole_d=0)) is not None)
check("диаметр без отверстий отклонен", v(dict(OK, holes=0)) is not None)
check("отверстие шире стенки отклонено", v(dict(OK, hole_d=50)) is not None)
check("диск (d=0) проходит", v(dict(OK, d=0)) is None, v(dict(OK, d=0)))

print("6. Экран получает текст результата")


class Screen:
    text = ""

    def show_results(self, text):
        Screen.text = text


pres = AppPresenter.__new__(AppPresenter)
pres.current_screen = Screen()
pres.handle_plasma_calculation(dict(OK))
check("в результате есть итог и сегменты",
      "ИТОГО РЕЗА НА ИЗДЕЛИЕ" in Screen.text and "ИЗ 3 СЕГМЕНТОВ" in Screen.text,
      Screen.text)
pres.handle_plasma_calculation(dict(OK, S=0))
check("ошибка ввода показывается на экране", Screen.text.startswith("ОШИБКА"),
      Screen.text)

print(f"\nИтого: пройдено {passed}, провалено {failed}")
sys.exit(1 if failed else 0)
