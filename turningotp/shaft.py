import tkinter as tk

from PIL import Image, ImageTk

from core.utils import ScrollableFrame, resource_path


class shaft(tk.Frame):
    def __init__(self, parent, presenter):
        super().__init__(parent)
        self.controller = presenter  # Наш AppPresenter
        self.inputs = []

        self._resize_job = None

        # --- Кнопка "Назад" ---
        tk.Button(self, text="← НАЗАД В МЕНЮ", font=("Arial", 9),
                  fg="#7f8c8d", relief="flat",
                  command=self.go_back).pack(anchor="w", pady=(0, 20))

        # Средний контейнер
        main_content = tk.Frame(self)
        main_content.pack(fill="both", expand=True, padx=10)

        # Левый блок (Ввод параметров)
        left_container = ScrollableFrame(main_content, width=320)
        left_container.pack(side="left", fill="y", padx=(0, 20))
        left_container.pack_propagate(False)
        left_frame = left_container.inner_frame
                 
        self.add_label(left_frame, "--- ГЕОМЕТРИЯ ДЕТАЛИ ---", bold=True)
        self.ent_Dt = self.add_entry(left_frame, "Внешний диаметр Dt (мм):")
        self.ent_t = self.add_entry(left_frame, "Толщина детали t (мм):")
        self.ent_Dc1 = self.add_entry(left_frame, "Диаметр проточки Dc1 (мм):")
        self.ent_c1 = self.add_entry(left_frame, "Длина проточки c1 (мм):")
        self.ent_Dm1 = self.add_entry(left_frame, "Диаметр проточки Dm1 (мм):")
        self.ent_m1 = self.add_entry(left_frame, "Длина проточки m1 (мм):")
        self.ent_Dc2 = self.add_entry(left_frame, "Диаметр проточки Dc2 (мм):")
        self.ent_c2 = self.add_entry(left_frame, "Длина проточки c2 (мм):")
        self.ent_Dm2 = self.add_entry(left_frame, "Диаметр проточки Dm2 (мм):")
        self.ent_m2 = self.add_entry(left_frame, "Длина проточки m2 (мм):")
        self.ent_Da = self.add_entry(left_frame, "Диаметр дна канавы Da (мм):")
        self.ent_a = self.add_entry(left_frame, "Ширина канавы a (мм):")

        self.add_label(left_frame, "--- КОНУСЫ ---", bold=True)
        self.ent_Dk1 = self.add_entry(left_frame, "Конус 1: больший Ø Dk1 (мм):")
        self.ent_dk1 = self.add_entry(left_frame, "Конус 1: меньший Ø dk1 (мм):")
        self.ent_lk1 = self.add_entry(left_frame, "Конус 1: длина lk1 (мм):")
        self.ent_Dk2 = self.add_entry(left_frame, "Конус 2: больший Ø Dk2 (мм):")
        self.ent_dk2 = self.add_entry(left_frame, "Конус 2: меньший Ø dk2 (мм):")
        self.ent_lk2 = self.add_entry(left_frame, "Конус 2: длина lk2 (мм):")

        self.add_label(left_frame, "--- ПАРАМЕТРЫ ЗАГОТОВКИ ---", bold=True)
        self.ent_D1 = self.add_entry(left_frame, "Внешний диаметр заготовки D1 (мм):")
        self.ent_S = self.add_entry(left_frame, "Толщина листа S (мм):")
               
        # Правый блок (Эскиз)
        self.right_frame = tk.Frame(main_content, bg="#ffffff", width=400)
        self.right_frame.pack(side="right", fill="both", expand=True)

        self.btn_show_img = tk.Button(self.right_frame, text="ПОКАЗАТЬ ЭСКИЗ",
                                     command=self.open_full_image)
        self.btn_show_img.pack(expand=True)

        self.img_label = tk.Label(self.right_frame, bg="#ffffff")
        self.img_label.pack(expand=True)
       
        self.bind("<Configure>", self.on_resize)
        self.set_image(resource_path("pics/shaft.png")) # Путь относительно корня проекта

        # Нижний блок (Кнопка + Результат)
        bottom_frame = tk.Frame(self)
        bottom_frame.pack(side="bottom", fill="x", padx=10, pady=10)

        self.btn_calc = tk.Button(bottom_frame, text="РАССЧИТАТЬ", bg="#2c3e50", fg="white",
                                 font=("Arial", 12, "bold"), command=self.run_calculation)
        self.btn_calc.pack(fill="x", pady=(0, 10), ipady=5)

        self.res_box = tk.Label(bottom_frame, text="Результат появится здесь",
                               font=("Consolas", 10), bg="#ecf0f1", relief="sunken",
                               height=8, anchor="nw", justify="left", padx=10, pady=10)
        self.res_box.pack(fill="x")

    # --- Методы UI ---
    def add_label(self, parent, text, bold=False):
        f = ("Arial", 10, "bold") if bold else ("Arial", 10)
        tk.Label(parent, text=text, font=f).pack(anchor="w", pady=(10, 2))

    def add_entry(self, parent, text):
        tk.Label(parent, text=text).pack(anchor="w")
        e = tk.Entry(parent, validate="key", validatecommand=self.controller.vcmd)
        e.pack(fill="x", pady=(0, 5))
        e.bind("<Return>", self.move_focus)
        self.inputs.append(e)
        return e

    def set_image(self, path):
        try:
            # Загружаем оригинал и храним его в памяти
            self.original_img = Image.open(path)
            self._update_image_display()
        except Exception:
            self.img_label.config(text=f"Файл {path} не найден", image='')
            self.original_img = None

    def _update_image_display(self):
        """Метод для перерисовки картинки под текущий размер контейнера"""
        if not hasattr(self, 'original_img') or self.original_img is None:
            return

        # Берем актуальные размеры правой панели
        win_w = self.right_frame.winfo_width()
        win_h = self.right_frame.winfo_height()

        # Если окно только открылось, размеры могут быть 1x1, задаем минимум
        if win_w < 10: win_w, win_h = 350, 350

        # Рассчитываем размер картинки (с отступами)
        # Учитываем пропорции оригинала через thumbnail
        img_copy = self.original_img.copy()
        img_copy.thumbnail((win_w - 30, win_h - 30), Image.Resampling.LANCZOS)
        
        self.photo = ImageTk.PhotoImage(img_copy)
        self.img_label.config(image=self.photo)

    def on_resize(self, event):
        # Обрабатываем событие только если изменился размер всего фрейма детали
        if event.widget == self:
            
            # 1. Быстро переключаем элементы интерфейса (это легкая операция, делаем сразу)
            if event.width > 650:
                self.btn_show_img.pack_forget()
                self.img_label.pack(expand=True, fill="both")
            else:
                self.img_label.pack_forget()
                self.btn_show_img.pack(expand=True)

            # 2. Логика Debounce для тяжелой картинки
            # Если таймер уже был запущен, отменяем его
            if self._resize_job is not None:
                self.after_cancel(self._resize_job)
            
            # Запускаем новый таймер. 
            # Картинка перерисуется только если окно не меняло размер 150 миллисекунд
            if event.width > 650:
                self._resize_job = self.after(150, self._update_image_display)

    def open_full_image(self):
        top = tk.Toplevel(self)
        top.title("Чертеж")
        
        if hasattr(self, 'original_img') and self.original_img:
            top.full_photo = ImageTk.PhotoImage(self.original_img)
            tk.Label(top, image=top.full_photo).pack(padx=10, pady=10)

    def move_focus(self, event):
        idx = self.inputs.index(event.widget)
        if idx < len(self.inputs) - 1:
            self.inputs[idx+1].focus_set()
        else:
            self.run_calculation()
        return "break"

    def go_back(self):
        self.controller.show_lathe_otp_menu()

    # --- Сбор данных для MVP ---
    def run_calculation(self):
        try:
            payload = {
                "Dt": float(self.ent_Dt.get() or 0),
                "t": float(self.ent_t.get() or 0),
                "Dc1": float(self.ent_Dc1.get() or 0),
                "c1": float(self.ent_c1.get() or 0),
                "Dm1": float(self.ent_Dm1.get() or 0),
                "m1": float(self.ent_m1.get() or 0),
                "Dc2": float(self.ent_Dc2.get() or 0),
                "c2": float(self.ent_c2.get() or 0),
                "Dm2": float(self.ent_Dm2.get() or 0),
                "m2": float(self.ent_m2.get() or 0),
                "Da": float(self.ent_Da.get() or 0),
                "a": float(self.ent_a.get() or 0),
                "Dk1": float(self.ent_Dk1.get() or 0),
                "dk1": float(self.ent_dk1.get() or 0),
                "lk1": float(self.ent_lk1.get() or 0),
                "Dk2": float(self.ent_Dk2.get() or 0),
                "dk2": float(self.ent_dk2.get() or 0),
                "lk2": float(self.ent_lk2.get() or 0),
                "D1": float(self.ent_D1.get() or 0),
                "S": float(self.ent_S.get() or 0),
            }
            # Отправляем в презентер с типом "shaft"
            self.controller.handle_lathe_calculation("shaft", payload)
        except ValueError:
            self.res_box.config(text="ОШИБКА: Введите числовые значения", fg="red")

    def show_results(self, text):
        self.res_box.config(text=text, fg="#2c3e50")