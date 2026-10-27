import tkinter as tk
from tkinter import filedialog

# Цвета эскиза: наружный контур, отверстия, незамкнутые участки
COLOR_OUTER = "#2c3e50"
COLOR_HOLE = "#2980b9"
COLOR_OPEN = "#c0392b"
MAX_DRAW_POINTS = 1500   # на контур; больше на эскизе все равно не различить


class TabPlasmaDxf(tk.Frame):
    """Плазменная резка детали по DXF-файлу: длина реза, врезки, масса.

    Файл можно бросить в окно программы с любого экрана (см. ui/dnd.py) или
    выбрать кнопкой. Эскиз показывает, какие линии программа приняла за рез:
    по нему сразу видно, если в длину попало лишнее."""

    def __init__(self, parent, presenter):
        super().__init__(parent)
        self.presenter = presenter
        self.current_path = None
        self._result = None

        tk.Button(self, text="← НАЗАД К ПЛАЗМЕ", font=("Arial", 9),
                  fg="#7f8c8d", relief="flat",
                  command=self.presenter.show_plasma_tab).pack(anchor="w", pady=(0, 10))

        tk.Label(self, text="ПЛАЗМЕННАЯ РЕЗКА: ДЕТАЛЬ ИЗ DXF",
                 font=("Arial", 10, "bold")).pack(anchor="w")

        drop = tk.Frame(self, bg="#ecf0f1", relief="groove", bd=2)
        drop.pack(fill="x", pady=(8, 8), ipady=6)
        tk.Label(drop, text="Перетащите DXF-файл в окно программы",
                 font=("Arial", 11, "bold"), fg="#2c3e50", bg="#ecf0f1").pack(pady=(6, 2))
        tk.Button(drop, text="или выберите файл…", font=("Arial", 9),
                  command=self.open_file).pack(pady=(0, 4))

        row = tk.Frame(self)
        row.pack(fill="x")
        tk.Label(row, text="Толщина листа S (мм), для массы:",
                 font=("Arial", 10)).pack(side="left")
        self.ent_S = tk.Entry(row, width=10, validate="key",
                              validatecommand=self.presenter.vcmd)
        self.ent_S.pack(side="left", padx=6)
        self.ent_S.bind("<Return>", lambda _e: self.recalc())
        self.btn_calc = tk.Button(row, text="ПЕРЕСЧИТАТЬ", bg="#2c3e50", fg="white",
                                  font=("Arial", 9, "bold"), command=self.recalc)
        self.btn_calc.pack(side="left")

        self.res_box = tk.Label(self, text="Файл еще не выбран.", justify="left",
                                anchor="nw", font=("Consolas", 10), bg="#ecf0f1",
                                relief="sunken", padx=10, pady=8)
        self.res_box.pack(fill="x", pady=(8, 6))
        # длинные предупреждения переносим по ширине окна, а не обрезаем
        self.res_box.bind("<Configure>",
                          lambda e: self.res_box.config(wraplength=max(200, e.width - 24)))

        self.canvas = tk.Canvas(self, bg="white", highlightthickness=1,
                                highlightbackground="#bdc3c7")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self._draw())
        tk.Label(self, text="Эскиз: черный — наружный контур, синий — отверстия, "
                            "красный — незамкнутые участки",
                 font=("Arial", 8), fg="#7f8c8d").pack(anchor="w")

    # --- ввод ------------------------------------------------------------
    def open_file(self):
        path = filedialog.askopenfilename(
            title="Выберите DXF-файл детали",
            filetypes=[("Чертежи DXF", "*.dxf"), ("Все файлы", "*.*")])
        if path:
            self.presenter.handle_dxf_file(path)

    def recalc(self):
        if self.current_path:
            self.presenter.handle_dxf_file(self.current_path)
        else:
            self.show_results("Сначала перетащите DXF-файл в окно или выберите его.")

    def get_thickness(self):
        try:
            return float(self.ent_S.get() or 0)
        except ValueError:
            return 0.0

    # --- вывод -----------------------------------------------------------
    def show_results(self, text):
        self.res_box.config(text=text)

    def show_part(self, path, result):
        self.current_path = path
        self._result = result
        self._draw()

    def clear_part(self):
        self._result = None
        self._draw()

    def _draw(self):
        c = self.canvas
        c.delete("all")
        r = self._result
        if not r:
            return
        w, h = c.winfo_width(), c.winfo_height()
        if w < 20 or h < 20:
            return
        x0, y0, x1, y1 = r["bbox"]
        bw, bh = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
        pad = 12
        k = min((w - 2 * pad) / bw, (h - 2 * pad) / bh)
        ox = (w - bw * k) / 2
        oy = (h - bh * k) / 2

        def coords(pts):
            step = max(1, len(pts) // MAX_DRAW_POINTS)
            sel = pts[::step]
            if sel[-1] is not pts[-1]:
                sel = sel + [pts[-1]]
            out = []
            for x, y in sel:
                out += [ox + (x - x0) * k, h - (oy + (y - y0) * k)]   # ось Y вверх
            return out

        for cont in r["outers"]:
            c.create_line(*coords(cont["pts"]), fill=COLOR_OUTER, width=2)
        for cont in r["holes"]:
            c.create_line(*coords(cont["pts"]), fill=COLOR_HOLE, width=2)
        for cont in r["opened"]:
            xy = coords(cont["pts"])
            c.create_line(*xy, fill=COLOR_OPEN, width=2)
            for px, py in ((xy[0], xy[1]), (xy[-2], xy[-1])):
                c.create_oval(px - 4, py - 4, px + 4, py + 4, outline=COLOR_OPEN, width=2)
