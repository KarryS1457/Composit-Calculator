"""Тест ступеней вала и оси с пропущенной промежуточной ступенью (версия 1.2.4).

Ступень точится с диаметра предыдущей. Если промежуточная не задана, следующая
должна начинаться с последнего заданного диаметра, а не с Ø0. Проверка: деталь
с пропущенной ступенью считается так же, как та же деталь, где эта ступень
записана в предыдущее поле — геометрия у них одна и та же.

Ничего не пишет ни в журнал расчетов, ни в сетевую папку.
Запуск: python tests/test_otp_steps.py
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


pres = AppPresenter.__new__(AppPresenter)


def sec(item_type, params):
    # Сначала та же проверка ввода, что и на экране: такая деталь должна
    # проходить ее, иначе тест проверял бы недостижимый случай.
    err = pres._validate_geometry(dict(params), item_type)
    assert err is None, f"{item_type} {params}: {err}"
    return calc.calculate_lathe_time(item_type, dict(params))["time_sec"]


def same(name, item_type, gap, filled):
    a, b = sec(item_type, gap), sec(item_type, filled)
    check(name, abs(a - b) < 0.01, f"с пропуском {a:.2f}, без пропуска {b:.2f}")


SHAFT = dict(Dt=200, t=500, S=510)
AXLE = dict(D=150, t=400, S=410)

print("1. Вал")
same("Dm1 без Dc1 = проточка Dc1 того же размера", "shaft",
     dict(SHAFT, Dm1=185, m1=50), dict(SHAFT, Dc1=185, c1=50))
same("Dm2 без Dc2 = проточка Dc2 того же размера", "shaft",
     dict(SHAFT, Dm2=185, m2=50), dict(SHAFT, Dc2=185, c2=50))
same("канава Da без Dm1 точится от Dc1", "shaft",
     dict(SHAFT, Dc1=190, c1=100, Da=180, a=10),
     dict(SHAFT, Dc1=190, c1=100, Dm1=180, m1=10))
same("канава Da без Dc1 и Dm1 точится от Dt", "shaft",
     dict(SHAFT, Da=180, a=10), dict(SHAFT, Dc1=180, c1=10))
gap = sec("shaft", dict(SHAFT, Dm1=185, m1=50))
check("Dm1 без Dc1 больше не дает ~7892 сек", gap < 5000, f"{gap:.2f}")

print("2. Ось")
same("канава Da без Dc точится от D", "axle",
     dict(AXLE, Da=140, a=20), dict(AXLE, Dc=140, c=20))
# Экран оси выбирает axle2, если задана ступень Dm/m
same("ось 2: Dm без Dc = проточка Dc того же размера", "axle2",
     dict(AXLE, Dm=140, m=20), dict(AXLE, Dc=140, c=20))
same("ось 2: Da без Dm точится от Dc", "axle2",
     dict(AXLE, Dc=145, c=100, Dm=0, m=0, Da=140, a=20),
     dict(AXLE, Dc=145, c=100, Dm=140, m=20))

print("3. Полностью заполненные детали считаются как раньше")
# Ветка beta-interpolation: коэффициент вспомогательных работ интерполируется,
# поэтому значения отличаются от main/beta (там 4421.74 и 1829.95 сек).
full = sec("shaft", dict(SHAFT, Dc1=190, c1=100, Dm1=185, m1=50, Da=180, a=10))
check("вал с полной цепочкой — 4411.00 сек", abs(full - 4411.00) < 0.01, f"{full:.2f}")
full = sec("axle", dict(AXLE, Dc=145, c=100, Da=140, a=20))
check("ось Dc + Da — 1790.05 сек", abs(full - 1790.05) < 0.01, f"{full:.2f}")

print(f"\nИтого: пройдено {passed}, провалено {failed}")
sys.exit(1 if failed else 0)
