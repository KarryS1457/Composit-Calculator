"""Тест: встроенные нормы программы сверены с эталоном и закреплены.

Нормы из core/data.py — то, по чему программа считает, пока нет файла норм,
и с чего начинает редактор норм. До этого теста изменение числа в этих
таблицах тесты замечали в 2% случаев.

1. Таблицы из эталонного Excel «Расчет токарки новый.xlsm» сверяются с ним
   ячейка в ячейку:
     - обороты шпинделя (лист «Лист1», Таблица3);
     - режимы резания, ширина канавочного резца, подача на канаву
       (лист «Типы станков», Таблица5);
     - диапазоны выбора станка (формула B78 листа «Получение данных для расчета»);
     - коэффициент вспомогательных работ (лист «Кооф вспом работ», Таблица6);
     - обороты и съем при нарезании резьбы (листы «Обороты резьба машин»,
       «Расчет резьбы», «Типы станков») — эти числа записаны прямо в расчете.
2. Таблицы, первоисточника которых в репозитории в читаемом виде нет (нормы
   сварки и скорости снятия фасок — normi.pdf, припуск на диаметр заготовки,
   подбор колонок Excel для 2-й проточки и канавы), сверяются со снимком
   tests/norms_snapshot.json. Снимок сделан с кода версии 1.2.5, с normi.pdf
   он не сверялся: тест ловит изменение, но не исходную опечатку.
   Припуск плазмы и плотность стали закреплены в test_plasma.

Нормы берутся из кода, а не из файлов норм: при импорте core.data программа
подтягивает нормы из сетевой папки и профиля пользователя, и тест проверял бы
их, а не код.

Если норму в коде меняют НАМЕРЕННО: для таблиц из п.1 — сначала в Excel; для
п.2 — обновить снимок командой
    python tests/test_norms_tables.py --update-snapshot
и изменение будет видно в истории git рядом с правкой кода.

Ничего не пишет ни в журнал расчетов, ни в сетевую папку, ни в профиль.
Запуск: python tests/test_norms_tables.py
"""
import ast
import json
import logging
import math
import os
import re
import sys
import types
import warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.stdout.reconfigure(errors="replace")   # «×» и «Ø» есть не в каждой кодировке консоли

import openpyxl

EXCEL = os.path.join(ROOT, "Калькулятор точения", "Расчет токарки новый.xlsm")
SNAPSHOT = os.path.join(ROOT, "tests", "norms_snapshot.json")

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  OK   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {detail}")


def builtin_norms():
    """Нормы, записанные в core/data.py, без вызовов на уровне модуля
    (перенос старых файлов, синхронизация с сетью, загрузка файла норм)."""
    path = os.path.join(ROOT, "core", "data.py")
    tree = ast.parse(open(path, encoding="utf-8").read())
    tree.body = [n for n in tree.body
                 if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Call))]
    ns = {"__name__": "builtin_norms", "__file__": path}
    exec(compile(tree, path, "exec"), ns)
    return types.SimpleNamespace(**ns)


def snapshot_of(n):
    """Таблицы без первоисточника в репозитории — в виде файла норм."""
    return json.loads(json.dumps({
        "НОРМЫ_СВАРКИ": {gost: {"толщина_мм": th, "норма_мин_м": tm}
                         for gost, (th, tm) in n.WELD_DATA.items()},
        "ФАСКИ_СВАРКА": [{"макс_толщина_мм": c["max_s"], "толщина_мм": c["x"],
                          "норма_мм_мин": c["y"]} for c in n.CHAMFER_DATA],
        "ПРИПУСК_НА_ДИАМЕТР": {str(k): v for k, v in n.ADMISSION_DATA.items()},
        "КОЛОНКА_ОБОРОТОВ_EXCEL": n.APPROX_RPM_COL,
        "КОЛОНКА_ПОДАЧ_EXCEL": n.APPROX_FEED_COL,
    }, ensure_ascii=False))


def write_snapshot(snap):
    text = json.dumps(snap, ensure_ascii=False, indent=2)
    # списки чисел — в одну строку, чтобы таблица читалась и правка была видна в git
    text = re.sub(r"\[\s+([^\[\]{}]*?)\s+\]",
                  lambda m: "[" + re.sub(r"\s+", " ", m.group(1)) + "]", text)
    with open(SNAPSHOT, "w", encoding="utf-8") as f:
        f.write(text + "\n")


def diff(got, want, path=""):
    """Пути к ячейкам, где код расходится со снимком."""
    if isinstance(want, dict) and isinstance(got, dict):
        for k in sorted(set(got) | set(want), key=str):
            if k not in got:
                yield f"{path}/{k}: нет в коде"
            elif k not in want:
                yield f"{path}/{k}: нет в снимке"
            else:
                yield from diff(got[k], want[k], f"{path}/{k}")
    elif isinstance(want, list) and isinstance(got, list):
        if len(got) != len(want):
            yield f"{path}: {len(got)} значений вместо {len(want)}"
        for i, (a, b) in enumerate(zip(got, want)):
            yield from diff(a, b, f"{path}[{i}]")
    elif got != want:
        yield f"{path}: {got!r} вместо {want!r}"


N = builtin_norms()

if "--update-snapshot" in sys.argv:
    write_snapshot(snapshot_of(N))
    print(f"Снимок норм обновлен: {SNAPSHOT}")
    sys.exit(0)

warnings.simplefilter("ignore")   # openpyxl: "Data Validation extension is not supported"
values = openpyxl.load_workbook(EXCEL, data_only=True)
formulas = openpyxl.load_workbook(EXCEL)

# Названия станков в Excel -> в программе. «К» в 16К20, «М» в 1М63/1М65 и «Л»
# в 0Л52 в Excel набраны русскими буквами.
MACHINE = {"0Л52": "0Л52", "16К20": "16K20", "1М63": "Кнуб(1M63)",
           "1М65": "Дип 500(1M65)", "VL-1600": "VL-1600", "CK5126": "CK5126"}


def rows(sheet):
    return [[c.value for c in r] for r in values[sheet].iter_rows()
            if any(c.value is not None for c in r)]


def num(v):
    return 0 if v is None else v      # пустая ячейка Excel — 0 в программе


print("1. Обороты шпинделя (Excel: «Лист1», Таблица3)")
t = rows("Лист1")
axis = [r[0] for r in t[1:]]
check(f"ось диаметров {axis[0]}..{axis[-1]} мм ({len(axis)} шт) как в Excel",
      N.TURNING_AXIS == axis, N.TURNING_AXIS)
excel_machines = {MACHINE.get(h, h) for h in t[0][1:]}
check("станки те же, что колонки Excel", set(N.TURNING_DATA) == excel_machines,
      (sorted(N.TURNING_DATA), sorted(excel_machines)))
for j, head in enumerate(t[0][1:], 1):
    m = MACHINE.get(head, head)
    diams, rpms = N.TURNING_DATA.get(m, ([], []))
    bad = [f"Ø{d}: {got} вместо {num(r[j])}" for d, got, r in zip(axis, rpms, t[1:])
           if got != num(r[j])]
    check(f"{m}: обороты на всех {len(axis)} диаметрах как в Excel",
          list(diams) == axis and len(rpms) == len(axis) and not bad, bad[:5])

print("2. Режимы резания и канава (Excel: «Типы станков», Таблица5)")
t = rows("Типы станков")
heads = [MACHINE.get(h, h) for h in t[0][1:]]
row = {str(r[0]).strip(): [num(v) for v in r[1:]] for r in t[1:]}
# порядок как в FEEDRATE_DATA: [глубина продольная, глубина поперечная,
# подача продольная, подача поперечная, скорость резания фасок]
FEED_ROWS = ["Сием продольное точение", "Сием поперечное точение", "Подача продольная",
             "Подача поперечная", "Скорость резания фасок мм/мин"]
for k, m in enumerate(heads):
    want = [row[r][k] for r in FEED_ROWS]
    check(f"{m}: глубины, подачи и скорость фасок как в Excel",
          N.FEEDRATE_DATA.get(m) == want, (N.FEEDRATE_DATA.get(m), want))
check("ширина канавочного резца по всем станкам как в Excel",
      [N.GROOVE_INSERT_WIDTH.get(m) for m in heads] == row["ширина канавочного резца"],
      ([N.GROOVE_INSERT_WIDTH.get(m) for m in heads], row["ширина канавочного резца"]))
check("подача на канаву по всем станкам как в Excel",
      [N.GROOVE_FEED.get(m) for m in heads] == row["Подача на канаву"],
      ([N.GROOVE_FEED.get(m) for m in heads], row["Подача на канаву"]))
# Отдельных режимов для внутреннего точения в программе нет — она берет
# наружные. Это верно, пока в Excel они совпадают.
check("в Excel режимы внутреннего точения равны наружным (программа берет наружные)",
      row["Сием продольное внутр. Точение"] == row["Сием продольное точение"]
      and row["Подача продольная внутр. Точение"] == row["Подача продольная"])

print("3. Диапазоны выбора станка (Excel: формула B78)")
b78 = formulas["Получение данных для расчета"]["B78"].value
limits = [int(x) for x in re.findall(r">(\d+)", b78)]
# в B78 станок записан как «16к20»: Excel сравнивает названия без учета регистра
by_name = {k.casefold(): v for k, v in MACHINE.items()}
names = [by_name[s.casefold()] for s in re.findall(r'"([^"]+)"', b78)
         if s.casefold() in by_name][::-1]
want = {}
for m, lo, hi in zip(names, [-1] + limits, limits):
    want[m] = (lo + 1, hi)
check(f"границы {', '.join(map(str, limits))} мм по станкам как в B78",
      len(names) == len(limits) == 4 and N.RANGES_DATA == want, (N.RANGES_DATA, want))

print("4. Коэффициент вспомогательных работ (Excel: «Кооф вспом работ», Таблица6)")
t = rows("Кооф вспом работ")
s_axis = t[1][1:]
check(f"толщины листа S от {s_axis} как в Excel", N.AWC_S == s_axis, N.AWC_S)
bad = []
for r in t[2:]:
    got = N.AWC_DATA.get(r[0])
    if got is None or len(got) != len(r) - 1:
        bad.append(f"D1={r[0]}: строки нет или другой длины")
        continue
    bad += [f"D1={r[0]}, S={s}: {a} вместо {b}" for s, a, b in zip(s_axis, got, r[1:])
            if abs(a - b) > 1e-9]
check(f"все {len(t) - 2}×{len(s_axis)} коэффициентов как в Excel",
      not bad and set(N.AWC_DATA) == {r[0] for r in t[2:]}, bad[:5])

print("5. Резьба (Excel: «Обороты резьба машин», «Расчет резьбы»)")
from core import calculations as calc   # noqa: E402  (резьба зашита в расчет)
from core.logger import log             # noqa: E402

log.setLevel(logging.CRITICAL)          # отладка расчета заслоняет итог теста

rpm = {r[0]: r[1] for r in rows("Обороты резьба машин")[1:]}
cut = row["съем на резьбе"][heads.index("16K20")]      # B8 берет колонку 16К20
thread = formulas["Расчет резьбы"]
hand_out = int(re.search(r"B2<(\d+)", thread["B5"].value).group(1))
hand_in = int(re.search(r"B2<(\d+)", thread["B6"].value).group(1))
check(f"ручная резьба: внешняя до М{hand_out}, внутренняя до М{hand_in} (как в Excel)",
      (hand_out, hand_in) == (16, 36), (hand_out, hand_in))
H, L = 2, 30
for th_pos, M, kind in ((1, hand_out - 0.1, "Внеш.руч."), (1, hand_out, "Внеш.маш"),
                        (0, hand_in - 0.1, "Внутр.руч"), (0, hand_in, "Внутр.маш")):
    p = dict(D=120, d=80, t=40, S=46, D1=130, D2=70, M=M, H=H, L=L, th_pos=th_pos)
    got = calc.calculate_lathe_time("threaded_bushing", p)["thread_sec"]
    passes = math.ceil((H / 2) * 1.1 / cut)
    want = L * passes / (rpm[kind] * H) * 60
    check(f"М{M:g}, {kind}: {rpm[kind]} об/мин, съем {cut} мм — {want:.1f} сек",
          abs(got - want) < 1e-6, f"получено {got:.3f}")

print("6. Таблицы без первоисточника в репозитории (снимок norms_snapshot.json)")
try:
    with open(SNAPSHOT, encoding="utf-8") as f:
        snap = json.load(f)
except OSError:
    snap = None
check("снимок норм есть", snap is not None, SNAPSHOT)
got = snapshot_of(N)
def count(x):
    if isinstance(x, dict):
        return sum(count(v) for v in x.values())
    if isinstance(x, list):
        return sum(count(v) for v in x)
    return 1


for section in (snap or {}):
    bad = list(diff(got.get(section), snap[section], section))
    check(f"{section}: {count(snap[section])} значений как в снимке", not bad, bad[:5])
check("в коде нет таблиц, которых нет в снимке", set(got) == set(snap or {}),
      sorted(set(got) - set(snap or {})))

print("7. Таблицы правильной формы (на этом держится поиск по ним)")
check("сварка: толщины по возрастанию, к каждой своя норма",
      all(len(th) == len(tm) and th == sorted(set(th)) for th, tm in N.WELD_DATA.values()))
check("фаски под сварку: диапазоны и толщины по возрастанию",
      [c["max_s"] for c in N.CHAMFER_DATA] == sorted(c["max_s"] for c in N.CHAMFER_DATA)
      and all(len(c["x"]) == len(c["y"]) and c["x"] == sorted(c["x"]) for c in N.CHAMFER_DATA))
check("коэффициент вспомогательных работ: S и D1 по возрастанию",
      N.AWC_S == sorted(N.AWC_S) and list(N.AWC_DATA) == sorted(N.AWC_DATA))
ranges = sorted(N.RANGES_DATA.values())
check("диапазоны станков идут подряд, без дыр и наложений",
      all(lo <= hi for lo, hi in ranges)
      and all(b[0] == a[1] + 1 for a, b in zip(ranges, ranges[1:])), ranges)

print(f"\nИтого: пройдено {passed}, провалено {failed}")
sys.exit(1 if failed else 0)
