# =====================================================================
# РАЗБОР DXF ДЛЯ ПЛАЗМЕННОЙ РЕЗКИ
#
# Из чертежа детали достаем то, что нужно для нормы плазмы: длину реза,
# число врезок (каждый замкнутый контур — отдельная врезка), площадь и
# массу детали, габарит. Нормы времени сюда пока не входят — их добавим,
# когда будут известны скорости резки и время врезки по толщинам.
#
# Какие линии считаются резом:
#   - объекты LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE, SPLINE, ELLIPSE;
#   - в файлах из КОМПАС — только основная линия (тип K5LT_BASIC): тонкая
#     (K5LT_THIN) там тоже сплошная, но это не контур, а вспомогательные
#     и выносные линии;
#   - в файлах из других программ — любая сплошная линия (без штрихов).
# Пропускаются: размеры, тексты, штриховка, точки, вспомогательные прямые
# (XLINE/RAY) и блоки. Блоки не разбираем намеренно: в КОМПАС блоком
# выгружается рамка с основной надписью, и она попала бы в длину реза.
# =====================================================================
import math
import os

from core import data

CUT_TYPES = {"LINE", "ARC", "CIRCLE", "LWPOLYLINE", "POLYLINE", "SPLINE", "ELLIPSE"}

# Подписи пропущенных объектов для отчета
SKIPPED_NAMES = {
    "DIMENSION": "размеры", "XLINE": "вспомогательные прямые", "RAY": "лучи",
    "TEXT": "тексты", "MTEXT": "тексты", "HATCH": "штриховка", "POINT": "точки",
    "INSERT": "блоки (рамка, штамп)", "LEADER": "выноски", "MULTILEADER": "выноски",
    "SOLID": "заливки", "VIEWPORT": "видовые экраны",
}

# Концы ближе этого расстояния считаем одной точкой (мм). CAD-программы
# оставляют на стыках погрешность в тысячные доли миллиметра.
JOIN_TOL = 0.05
# Шаг, с которым кривые заменяются ломаной: отклонение от дуги не больше
# 0.01 мм, ошибка длины — сотые доли процента.
FLAT_DIST = 0.01

# $INSUNITS -> множитель до миллиметров. 0 — единицы не указаны, считаем мм.
UNITS_TO_MM = {0: 1.0, 1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}


class DxfError(Exception):
    """Ошибка, которую можно показать пользователю как есть."""


def _resolved_linetype(doc, entity):
    lt = entity.dxf.get("linetype", "BYLAYER")
    if lt.upper() == "BYLAYER":
        try:
            lt = doc.layers.get(entity.dxf.get("layer", "0")).dxf.linetype
        except Exception:
            lt = "CONTINUOUS"
    return lt


def _is_cut_line(doc, entity):
    lt = _resolved_linetype(doc, entity)
    upper = lt.upper()
    if upper.startswith("K5LT_"):                  # выгрузка из КОМПАС
        return upper == "K5LT_BASIC"
    if upper in ("CONTINUOUS", "BYBLOCK"):
        return True
    try:                                            # сплошная = без штрихов
        return not doc.linetypes.get(lt).simplified_line_pattern()
    except Exception:
        return False


def _flatten(entity, scale):
    from ezdxf import path as ezpath
    p = ezpath.make_path(entity)
    pts = [(v.x * scale, v.y * scale) for v in p.flattening(distance=FLAT_DIST / scale)]
    return pts


def _length(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def _area(pts):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2


def _bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _inside(pt, poly):
    """Точка внутри многоугольника (луч вправо, четность пересечений)."""
    x, y = pt
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y):
            if x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
    return inside


def _key(pt):
    return (round(pt[0] / JOIN_TOL), round(pt[1] / JOIN_TOL))


def _chain(pieces):
    """Склейка кусков в контуры по совпадающим концам.

    pieces: список ломаных. Возвращает (замкнутые, незамкнутые)."""
    closed, rest = [], []
    for p in pieces:
        if len(p) >= 3 and math.dist(p[0], p[-1]) <= JOIN_TOL:
            closed.append(p)
        else:
            rest.append(p)

    # указатель концов: ячейка сетки -> индексы кусков, у которых там конец
    ends = {}
    for i, p in enumerate(rest):
        for pt in (p[0], p[-1]):
            ends.setdefault(_key(pt), set()).add(i)

    def neighbours(pt):
        kx, ky = _key(pt)
        found = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                found |= ends.get((kx + dx, ky + dy), set())
        return found

    used = [False] * len(rest)
    opened = []
    for i in range(len(rest)):
        if used[i]:
            continue
        used[i] = True
        cur = list(rest[i])
        for _side in range(2):          # наращиваем хвост, потом голову
            while math.dist(cur[0], cur[-1]) > JOIN_TOL:
                nxt = None
                for j in neighbours(cur[-1]):
                    if used[j]:
                        continue
                    q = rest[j]
                    if math.dist(cur[-1], q[0]) <= JOIN_TOL:
                        nxt = q[1:]
                    elif math.dist(cur[-1], q[-1]) <= JOIN_TOL:
                        nxt = q[-2::-1]
                    if nxt is not None:
                        used[j] = True
                        break
                if nxt is None:
                    break
                cur += nxt
            if math.dist(cur[0], cur[-1]) <= JOIN_TOL:
                break
            cur.reverse()
        if len(cur) >= 3 and math.dist(cur[0], cur[-1]) <= JOIN_TOL:
            closed.append(cur)
        else:
            opened.append(cur)
    return closed, opened


def _piece_signature(pts):
    """Отпечаток куска для поиска повторов: одинаковые концы и длина,
    без учета направления."""
    a, b = _key(pts[0]), _key(pts[-1])
    n = len(pts)
    # средние точки берем парой: у куска, нарисованного в обратную сторону,
    # они те же самые, только в другом порядке
    mid = frozenset((_key(pts[n // 2]), _key(pts[(n - 1) // 2])))
    return (min(a, b), max(a, b), round(_length(pts), 1), mid)


def analyse(path, thickness=0.0):
    """Разбор DXF-файла. Возвращает словарь с результатами (размеры в мм).

    thickness — толщина листа S, мм: нужна только для массы (0 — не считать).
    Бросает DxfError с понятным текстом, если файл не прочитать."""
    try:
        import ezdxf
    except ImportError as e:  # pragma: no cover — библиотека входит в сборку
        raise DxfError(f"Не установлена библиотека чтения DXF (ezdxf): {e}") from e

    if not os.path.exists(path):
        raise DxfError(f"Файл не найден: {path}")
    try:
        doc = ezdxf.readfile(path)
    except IOError as e:
        raise DxfError(f"Не удалось открыть файл: {e}") from e
    except ezdxf.DXFStructureError as e:
        raise DxfError(f"Файл поврежден или это не DXF: {e}") from e

    warnings = []
    units = doc.header.get("$INSUNITS", 0)
    scale = UNITS_TO_MM.get(units)
    if scale is None:
        scale = 1.0
        warnings.append(f"Единицы чертежа не распознаны (код {units}) — размеры приняты в мм.")
    elif units not in (0, 4):
        warnings.append(f"Чертеж в других единицах (код {units}) — пересчитано в мм.")

    skipped = {}
    pieces, circles = [], {}
    signatures = set()
    duplicates = 0
    for e in doc.modelspace():
        t = e.dxftype()
        if t not in CUT_TYPES:
            name = SKIPPED_NAMES.get(t, f"прочее ({t})")
            skipped[name] = skipped.get(name, 0) + 1
            continue
        if not _is_cut_line(doc, e):
            skipped["тонкие и штриховые линии"] = skipped.get("тонкие и штриховые линии", 0) + 1
            continue
        try:
            pts = _flatten(e, scale)
        except Exception:
            skipped[f"нечитаемые ({t})"] = skipped.get(f"нечитаемые ({t})", 0) + 1
            continue
        if len(pts) < 2 or _length(pts) < 1e-6:
            continue
        sig = _piece_signature(pts)
        if sig in signatures:
            duplicates += 1           # одна и та же линия нарисована дважды
            continue
        signatures.add(sig)
        if t == "CIRCLE":
            circles[id(pts)] = 2 * e.dxf.radius * scale
        pieces.append(pts)

    if not pieces:
        hint = ""
        if skipped.get("блоки (рамка, штамп)"):
            hint = ("\nВозможно, деталь сохранена блоком — разбейте блок перед "
                    "выгрузкой в DXF.")
        raise DxfError("В файле не найдено контура детали." + hint)

    closed, opened = _chain(pieces)

    # Вложенность контуров: внешний контур детали — четная глубина (0, 2…),
    # отверстие — нечетная. Так верно считаются и отверстия, и деталь,
    # вырезанная внутри отверстия другой детали.
    info = []
    for pts in closed:
        info.append({"pts": pts, "len": _length(pts), "area": _area(pts),
                     "bbox": _bbox(pts), "diam": circles.get(id(pts))})
    info.sort(key=lambda c: c["area"], reverse=True)
    for i, c in enumerate(info):
        x0, y0, x1, y1 = c["bbox"]
        depth = 0
        for big in info[:i]:
            bx0, by0, bx1, by1 = big["bbox"]
            if bx0 <= x0 and by0 <= y0 and bx1 >= x1 and by1 >= y1 and _inside(c["pts"][0], big["pts"]):
                depth += 1
        c["hole"] = depth % 2 == 1

    outers = [c for c in info if not c["hole"]]
    holes = [c for c in info if c["hole"]]
    open_info = [{"pts": p, "len": _length(p), "gap": math.dist(p[0], p[-1])} for p in opened]

    net_area = sum(c["area"] for c in outers) - sum(c["area"] for c in holes)
    cut_len = sum(c["len"] for c in info) + sum(o["len"] for o in open_info)
    all_pts = [p for c in info for p in c["pts"]] + [p for o in open_info for p in o["pts"]]
    x0, y0, x1, y1 = _bbox(all_pts)

    # Отверстия-окружности группируем по диаметру: "Ø33 — 5 шт"
    round_holes = {}
    other_holes = []
    for h in holes:
        if h["diam"]:
            d = round(h["diam"], 2)
            round_holes[d] = round_holes.get(d, 0) + 1
        else:
            other_holes.append(h)

    if len(outers) > 1:
        warnings.append(f"В файле {len(outers)} отдельных деталей — длина и масса "
                        f"посчитаны на все сразу.")
    if open_info:
        gaps = ", ".join(f"{o['gap']:.2f}" for o in open_info[:5])
        warnings.append(f"Незамкнутых участков: {len(open_info)} (зазор между концами, мм: "
                        f"{gaps}{'…' if len(open_info) > 5 else ''}). Каждый считается "
                        f"отдельной врезкой; площадь и масса без них неточны.")
    if duplicates:
        warnings.append(f"Повторяющихся линий: {duplicates} — в длину реза не включены.")

    mass = data.STEEL_DENSITY * thickness * net_area / 1000 if thickness > 0 else None

    return {
        "file": os.path.basename(path),
        "cut_len": cut_len,
        "pierces": len(info) + len(open_info),
        "outers": outers,
        "holes": holes,
        "round_holes": dict(sorted(round_holes.items())),
        "other_holes": other_holes,
        "opened": open_info,
        "area": net_area,
        "size": (x1 - x0, y1 - y0),
        "bbox": (x0, y0, x1, y1),
        "thickness": thickness,
        "mass": mass,
        "skipped": skipped,
        "duplicates": duplicates,
        "warnings": warnings,
    }
