"""Тест экрана «Анализ контуров DXF» (бывшая программа dxf_analyser.exe).

Проверяет:
  - длины отрезков, дуг, окружностей, полилиний с дугами, сплайнов и эллипсов;
  - на чертежах без сплайнов и эллипсов итог совпадает с алгоритмом старой
    программы (он повторен здесь дословно, как reference_length);
  - в отличие от разбора для плазмы, тонкие, штриховые и повторяющиеся линии
    входят в длину;
  - подсчет по одному слою, разбивка по слоям, пересчет единиц;
  - понятные ошибки: нет линий, не DXF, нет такого слоя;
  - экран: открывается из меню, показывает мм и м, список слоев, перетащенный
    файл разбирается на этом же экране, а не уводит на экран плазмы.

Чертежи создаются во временной папке. Ничего не пишет ни в журнал расчетов,
ни в сетевую папку.
Запуск: python tests/test_dxf_contour.py
"""
import logging
import math
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(errors="replace")

import ezdxf

from core import calc_log, dxf_contour, dxf_cut
from core.logger import log

calc_log.log_calc = lambda *a, **k: None
log.setLevel(logging.CRITICAL)

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  OK   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {detail}")


def near(a, b, tol=0.01):
    return abs(a - b) <= tol


def reference_length(dxf_file_path, target_layer=None):
    """Алгоритм старой программы dxf_analyser.exe один в один (без сплайнов:
    на них старая программа падала)."""
    doc = ezdxf.readfile(dxf_file_path)
    total = 0.0

    def prim(entity):
        if entity.dxftype() == "LINE":
            s, e = entity.dxf.start, entity.dxf.end
            return math.hypot(e.x - s.x, e.y - s.y)
        if entity.dxftype() == "CIRCLE":
            return 2 * math.pi * entity.dxf.radius
        if entity.dxftype() == "ARC":
            a0 = math.radians(entity.dxf.start_angle)
            a1 = math.radians(entity.dxf.end_angle)
            if a1 < a0:
                a1 += 2 * math.pi
            return entity.dxf.radius * (a1 - a0)
        return 0.0

    for entity in doc.modelspace():
        if target_layer and entity.dxf.layer != target_layer:
            continue
        if entity.dxftype() in ("LINE", "CIRCLE", "ARC"):
            total += prim(entity)
        elif entity.dxftype() in ("LWPOLYLINE", "POLYLINE"):
            for sub in entity.virtual_entities():
                total += prim(sub)
    return total


tmp = tempfile.mkdtemp(prefix="dxf_contour_test_")


def save(doc, name):
    path = os.path.join(tmp, name)
    doc.saveas(path)
    return path


try:
    # --- чертеж без сплайнов: сверка со старой программой ---------------
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4
    doc.layers.add("КОНТУР")
    doc.layers.add("ОСИ")
    msp = doc.modelspace()
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "КОНТУР"})               # 100
    msp.add_line((0, 0), (30, 40), dxfattribs={"layer": "КОНТУР"})               # 50
    msp.add_circle((50, 50), 10, dxfattribs={"layer": "КОНТУР"})                 # 20π
    msp.add_arc((0, 0), 10, 270, 90, dxfattribs={"layer": "КОНТУР"})             # через 0°: 10π
    # квадрат 20×20 с одной стороной-полуокружностью (выпуклость 1)
    msp.add_lwpolyline([(0, 0, 0), (20, 0, 1), (20, 20, 0), (0, 20, 0)],
                       format="xyb", close=True, dxfattribs={"layer": "КОНТУР"})  # 60 + 10π
    msp.add_line((0, -10), (0, 110), dxfattribs={"layer": "ОСИ", "linetype": "CENTER"})  # 120
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "КОНТУР"})               # повтор: 100
    blk = doc.blocks.new("РАМКА")
    blk.add_line((0, 0), (500, 0))
    msp.add_blockref("РАМКА", (0, 0))
    path = save(doc, "деталь.dxf")

    expected = 100 + 50 + 20 * math.pi + 10 * math.pi + 60 + 10 * math.pi + 120 + 100
    r = dxf_contour.analyse(path)
    check("общая длина: все типы линий", near(r["total"], expected), (r["total"], expected))
    check("совпадает со старой программой", near(r["total"], reference_length(path), 1e-6),
          (r["total"], reference_length(path)))
    check("осевая и повторная линии входят в длину (в отличие от плазмы)",
          r["total"] > dxf_cut.analyse(path)["cut_len"] + 200)
    check("дуга через 0° считается верно", near(r["by_type"]["дуги"][1], 10 * math.pi))
    check("полилиния с дугой", near(r["by_type"]["полилинии"][1], 60 + 10 * math.pi))
    check("разбивка по типам: 4 отрезка", r["by_type"]["отрезки"][0] == 4, r["by_type"])
    check("разбивка по слоям", near(r["by_layer"]["ОСИ"], 120)
          and near(r["by_layer"]["КОНТУР"], expected - 120), r["by_layer"])
    check("список слоев", r["layers"] == ["КОНТУР", "ОСИ"], r["layers"])
    check("блок не считается и отмечен", any("Блоков" in w for w in r["warnings"]), r["warnings"])

    r = dxf_contour.analyse(path, "ОСИ")
    check("только слой ОСИ", near(r["total"], 120) and r["layer"] == "ОСИ", r["total"])
    check("слой — как в старой программе", near(r["total"], reference_length(path, "ОСИ"), 1e-6))
    check("при выборе слоя список слоев полный", r["layers"] == ["КОНТУР", "ОСИ"])

    # --- сплайн и эллипс (старая программа на сплайне падала) -----------
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4          # ezdxf.new() по умолчанию ставит метры
    msp = doc.modelspace()
    # сплайн, точно повторяющий отрезок 0..100: длина 100
    msp.add_spline_control_frame([(0, 0), (25, 0), (50, 0), (75, 0), (100, 0)])
    msp.add_ellipse((0, 0), major_axis=(20, 0), ratio=0.5)       # a=20, b=10
    a, b = 20, 10
    h = ((a - b) / (a + b)) ** 2
    ellipse = math.pi * (a + b) * (1 + 3 * h / (10 + math.sqrt(4 - 3 * h)))   # Рамануджан
    r = dxf_contour.analyse(save(doc, "сплайн.dxf"))
    check("сплайн считается", near(r["by_type"]["сплайны"][1], 100, 0.05), r["by_type"])
    check("эллипс считается", near(r["by_type"]["эллипсы"][1], ellipse, 0.05),
          (r["by_type"].get("эллипсы"), ellipse))

    # --- единицы ---------------------------------------------------------
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 5                                  # сантиметры
    doc.modelspace().add_line((0, 0), (10, 0))
    r = dxf_contour.analyse(save(doc, "см.dxf"))
    check("сантиметры пересчитаны в мм", near(r["total"], 100) and r["warnings"], r)

    # --- ошибки ----------------------------------------------------------
    doc = ezdxf.new("R2018")
    doc.blocks.new("Б").add_line((0, 0), (10, 0))
    doc.modelspace().add_blockref("Б", (0, 0))
    try:
        dxf_contour.analyse(save(doc, "блок.dxf"))
        check("только блок — ошибка", False)
    except dxf_contour.DxfError as e:
        check("только блок — ошибка с подсказкой", "разбейте блок" in str(e), str(e))
    try:
        dxf_contour.analyse(path, "НЕТ_ТАКОГО")
        check("несуществующий слой — ошибка", False)
    except dxf_contour.DxfError as e:
        check("несуществующий слой — ошибка", "НЕТ_ТАКОГО" in str(e), str(e))
    bad = os.path.join(tmp, "не_dxf.dxf")
    with open(bad, "w") as f:
        f.write("это не чертеж")
    try:
        dxf_contour.analyse(bad)
        check("не DXF — ошибка", False)
    except dxf_contour.DxfError:
        check("не DXF — понятная ошибка", True)

    # --- экран -----------------------------------------------------------
    import tkinter as tk

    from model import AppModel
    from presenter import AppPresenter
    from ui.tab_dxf_contour import ALL_LAYERS, TabDxfContour
    from ui.tab_plasma_dxf import TabPlasmaDxf
    from view import MainView

    view = MainView()
    view.withdraw()
    pres = AppPresenter(AppModel(), view)
    pres.show_main_menu()
    pres.current_screen.btn_contour.invoke()
    scr = pres.current_screen
    check("кнопка в главном меню открывает экран", isinstance(scr, TabDxfContour),
          type(scr).__name__)

    pres.handle_contour_file(path, reset_layer=True)
    text = scr.res_box.cget("text")
    check("показаны мм и метры", f"{expected:.2f} мм" in text and f"{expected / 1000:.3f} м" in text,
          text[:200])
    check("показана разбивка по слоям", "По слоям:" in text and "ОСИ: 120.00 мм" in text)
    check("в списке слоев слои файла",
          list(scr.combo_layer.cget("values")) == [ALL_LAYERS, "КОНТУР", "ОСИ"],
          scr.combo_layer.cget("values"))

    scr.combo_layer.set("ОСИ")
    scr.recalc()
    text = scr.res_box.cget("text")
    check("пересчет по выбранному слою", "Слой: ОСИ" in text and "120.00 мм" in text, text[:120])

    pres.handle_dropped_files([path, os.path.join(tmp, "второй.txt")])
    text = scr.res_box.cget("text")
    check("перетащенный файл разобран на этом же экране",
          pres.current_screen is scr and "Брошено файлов: 2" in text, type(pres.current_screen).__name__)
    check("новый файл считается по всем слоям", scr.get_layer() is None and "Слой:" not in text)

    pres.handle_contour_file(bad)
    check("ошибка показана красным", scr.res_box.cget("fg") == "#c0392b"
          and "Ошибка загрузки" in scr.res_box.cget("text"))
    check("после ошибки файл забыт", scr.current_path is None)

    pres.show_main_menu()
    pres.handle_dropped_files([path])
    check("с главного меню файл по-прежнему уходит в разбор плазмы",
          isinstance(pres.current_screen, TabPlasmaDxf))
    view.destroy()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\nИтого: пройдено {passed}, провалено {failed}")
sys.exit(1 if failed else 0)
