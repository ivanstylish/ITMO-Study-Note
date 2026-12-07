"""俄语实验界面：左侧编辑场景，右侧查看同一次计算的结果。"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from .experiment import CASES, METHODS, load_case, run
from .output import draw_spectrum, export
from .scene_io import load_scene_json, matching_resolution, parse_number, save_scene_json
from lab3_color_sphere.color_conversion import scene_rgb
from lab3_color_sphere.geometry import validate

PAPER = "#f3f6f7"
INK = "#14303b"
MUTED = "#45606b"
ACCENT = "#006c65"
GEOMETRY = (
    ("width_mm", "Ширина W, мм"), ("height_mm", "Высота H, мм"),
    ("width_px", "Разрешение Wres, пикс."), ("height_px", "Разрешение Hres, пикс."),
    ("center_x_mm", "Центр xC, мм"), ("center_y_mm", "Центр yC, мм"),
    ("center_z_mm", "Центр zC, мм"), ("radius_mm", "Радиус r, мм"),
)
CAMERA = (
    ("observer_z_mm", "Наблюдатель zO, мм"), ("dx", "Направление dx"), ("dy", "Направление dy"),
    ("dz", "Направление dz"), ("screen_z_mm", "Экран Z, мм"),
    ("screen_distance_mm", "Расстояние f, мм (если задано)"),
)
LIGHT = (
    ("x_mm", "Положение xL, мм"), ("y_mm", "Положение yL, мм"), ("z_mm", "Положение zL, мм"),
    ("ax", "Ось ax"), ("ay", "Ось ay"), ("az", "Ось az"), ("intensity_w_sr", "I₀, Вт/ср"),
    ("R", "R (CIE RGB)"), ("G", "G (CIE RGB)"), ("B", "B (CIE RGB)"),
)
MATERIAL = tuple((channel, f"{channel} (CIE RGB)") for channel in "RGB")
VIEWS = ("Общая шкала sRGB", "По максимуму Y каждого изображения")


def number(value):
    return f"{value:.8g}"


def table(parent, columns, widths, height):
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=tuple(range(len(columns))), show="headings", height=height)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.grid(row=0, column=0, sticky="nsew")
    scroll.grid(row=0, column=1, sticky="ns")
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(0, weight=1)
    for i, (name, width) in enumerate(zip(columns, widths)):
        align = "w" if i == 0 else "e"
        tree.heading(i, text=name, anchor=align)
        tree.column(i, width=width, minwidth=min(width, 48), anchor=align)
    return frame, tree


def set_rows(tree, rows):
    tree.delete(*tree.get_children())
    for row in rows:
        tree.insert("", "end", values=[number(v) if isinstance(v, float) else v for v in row])


class LabApp:
    def __init__(self, root):
        self.root = root
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.result = None
        self.busy = self.filling = self.fresh = False
        self.editors = []
        self.status = tk.StringVar()
        self.result_note = tk.StringVar()
        root.title("Алгоритмы компьютерной графики · ЛР 4")
        root.geometry("1370x845")
        root.minsize(1180, 695)
        root.configure(background=PAPER)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.setup_style()
        header = ttk.Frame(root, padding=(18, 12, 18, 8))
        header.pack(fill="x")
        ttk.Label(header, text="Построение спектра по цвету", style="Title.TLabel").pack(anchor="w")
        # 先给状态栏预留空间，窄窗口也能完整显示校验错误。
        ttk.Label(root, textvariable=self.status, style="Status.TLabel",
                  padding=(18, 7), wraplength=1120).pack(fill="x", side="bottom")
        body = ttk.Frame(root, padding=(18, 0, 18, 6))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1, uniform="panes")
        body.columnconfigure(1, weight=2, uniform="panes")
        body.rowconfigure(0, weight=1)
        left, right = ttk.Frame(body), ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        right.grid(row=0, column=1, sticky="nsew")
        self.build_inputs(left)
        self.build_results(right)
        self.load_preset()

    def setup_style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=PAPER, foreground=INK)
        style.configure("Title.TLabel", font=("Segoe UI", 20, "bold"))
        style.configure("Section.TLabel", font=("Segoe UI", 12, "bold"))
        style.configure("Secondary.TLabel", foreground=MUTED)
        style.configure("Status.TLabel", foreground=INK, background="#e4edef")
        style.configure("TNotebook.Tab", font=("Segoe UI", 9), padding=(5, 8))
        style.map("TNotebook.Tab", background=[("selected", "#ffffff")])
        style.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", padding=(9, 6))
        style.map("Accent.TButton", background=[("disabled", "#a9bcbf"), ("active", "#00564f")])
        style.configure("Treeview", background="#ffffff", fieldbackground="#ffffff", rowheight=23)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), padding=(4, 4))

    def build_inputs(self, left):
        ttk.Label(left, text="Параметры сцены", style="Section.TLabel").pack(anchor="w", pady=(0, 5))
        scroll_area = ttk.Frame(left)
        scroll_area.pack(fill="both", expand=True)
        self.form_canvas = tk.Canvas(scroll_area, background=PAPER, highlightthickness=0, width=1)
        scroll = ttk.Scrollbar(scroll_area, orient="vertical", command=self.form_canvas.yview)
        self.form_canvas.configure(yscrollcommand=scroll.set)
        self.form_canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        form = ttk.Frame(self.form_canvas, padding=(0, 0, 8, 8))
        item = self.form_canvas.create_window(0, 0, window=form, anchor="nw")
        form.bind("<Configure>", lambda _: self.form_canvas.configure(scrollregion=self.form_canvas.bbox("all")))
        self.form_canvas.bind("<Configure>", lambda event: self.form_canvas.itemconfigure(item, width=event.width))
        # 滚轮只在左侧表单内滚动，右侧的表格和图形保留自己的操作。
        self.root.bind("<MouseWheel>", self.scroll_form, add="+")

        preset = self.group(form, "Вариант эксперимента")
        self.case_picker = ttk.Combobox(preset, values=tuple(CASES.values()), state="readonly")
        self.case_picker.current(0)
        self.case_picker.pack(fill="x")
        self.case_picker.bind("<<ComboboxSelected>>", self.load_preset)
        self.source_note = ttk.Label(preset, style="Secondary.TLabel", justify="left")
        self.source_note.pack(fill="x", pady=(5, 0))
        self.source_note.bind("<Configure>", lambda event: self.source_note.configure(wraplength=event.width))

        geometry = self.group(form, "Геометрия экрана и сферы",
                              "W, H: 100–10000 мм. Wres, Hres: 200–800 пикс.\n"
                              "xC, yC: ±10000 мм. zC: 0–10000 мм. r > 0.")
        self.scene_fields = self.fields(geometry, GEOMETRY, self.scene_edited)
        camera = self.group(form, "Наблюдатель и проекция",
                            "xO = yO = 0. Вектор взгляда должен быть ненулевым. "
                            "При заданном f экран расположен на расстоянии f по оси взгляда.")
        self.scene_fields.update(self.fields(camera, CAMERA, self.scene_edited))
        lights = self.group(form, "Точечные источники света",
                            "Координаты: ±10000 мм. I₀: 0,01–10000 Вт/ср. Ось ненулевая.")
        frame, self.light_table = table(lights, ("Свет", "xL", "yL", "zL", "I₀"), (44, 49, 49, 49, 57), 3)
        frame.pack(fill="x", pady=(0, 5))
        self.light_table.bind("<<TreeviewSelect>>", self.select_light)
        self.light_fields = self.fields(lights, LIGHT, self.light_edited)
        material = self.group(form, "Коэффициент диффузного отражения")
        self.kd_fields = self.fields(material, MATERIAL, self.mark_edited)
        self.group(form, "Спектральные параметры",
                   "380–780 нм, шаг 10 нм, 41 отсчёт. CIE RGB 1931. Опорный свет D65.")

        actions = ttk.Frame(left)
        actions.pack(fill="x", pady=(7, 0))
        actions.columnconfigure((0, 1), weight=1, uniform="actions")
        self.action_buttons = []
        for i, (title, command) in enumerate((
            ("Загрузить данные ЛР3", self.load_preset), ("Сбросить параметры", self.reset_fields),
            ("Загрузить JSON", self.choose_json), ("Сохранить JSON", self.write_json),
        )):
            button = ttk.Button(actions, text=title, command=command)
            button.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 4), pady=2)
            self.action_buttons.append(button)
        self.run_button = ttk.Button(actions, text="Восстановить и рассчитать",
                                     command=self.start, style="Accent.TButton")
        self.run_button.grid(row=2, column=0, sticky="ew", padx=(0, 4), pady=3)
        self.export_button = ttk.Button(actions, text="Сохранить результаты", command=self.save_results)
        self.export_button.grid(row=2, column=1, sticky="ew", pady=3)
        self.export_button.state(["disabled"])

    def group(self, parent, title, note=None):
        section = ttk.LabelFrame(parent, text=title, padding=(8, 5))
        section.pack(fill="x", pady=(0, 7))
        if note:
            hint = ttk.Label(section, text=note, style="Secondary.TLabel", justify="left")
            hint.pack(fill="x", pady=(0, 4))
            hint.bind("<Configure>", lambda event: hint.configure(wraplength=max(100, event.width)))
        return section

    def fields(self, parent, descriptions, callback):
        controls = ttk.Frame(parent)
        controls.pack(fill="x")
        controls.columnconfigure(1, weight=1)
        variables = {}
        for i, (key, label) in enumerate(descriptions):
            var = tk.StringVar()
            ttk.Label(controls, text=label).grid(row=i, column=0, sticky="w", pady=2, padx=(0, 8))
            entry = ttk.Entry(controls, textvariable=var, width=12)
            entry.grid(row=i, column=1, sticky="ew", pady=2)
            entry.bind("<FocusIn>", self.reveal_field)
            var.trace_add("write", partial(callback, key))
            self.editors.append(entry)
            variables[key] = var
        return variables

    def scroll_form(self, event):
        canvas = self.form_canvas
        x, y = event.x_root - canvas.winfo_rootx(), event.y_root - canvas.winfo_rooty()
        if 0 <= x < canvas.winfo_width() and 0 <= y < canvas.winfo_height():
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"
        return None

    def reveal_field(self, event):
        canvas = self.form_canvas
        y = event.widget.winfo_rooty() - canvas.winfo_rooty()
        region = canvas.bbox("all")
        if region and (y < 0 or y + event.widget.winfo_height() > canvas.winfo_height()):
            canvas.yview_moveto((canvas.canvasy(0) + y - 10) / max(region[3], 1))

    def load_preset(self, _event=None):
        self.case = tuple(CASES)[self.case_picker.current()]
        self.base_scene, self.source = load_case(self.case)
        self.base_kd_rgb, self.base_light_rgb = scene_rgb(self.base_scene)
        self.json_source = None
        self.reset_fields()
        self.start()

    def reset_fields(self):
        self.filling = True
        scene = self.base_scene
        p = {key: getattr(scene, key) for key, _ in GEOMETRY + CAMERA if hasattr(scene, key)}
        p.update(zip(("dx", "dy", "dz"), scene.direction))
        for key, var in self.scene_fields.items():
            var.set("" if p[key] is None else str(p[key]))
        for key, value in zip("RGB", self.base_kd_rgb):
            self.kd_fields[key].set(str(value))
        self.light_values = []
        for light, rgb in zip(scene.lights, self.base_light_rgb):
            values = {key: getattr(light, key) for key, _ in LIGHT if hasattr(light, key)}
            values.update(zip(("ax", "ay", "az"), light.axis))
            values.update(zip("RGB", rgb))
            self.light_values.append({key: str(value) for key, value in values.items()})
        self.light_table.delete(*self.light_table.get_children())
        for i, row in enumerate(self.light_values):
            self.light_table.insert("", "end", iid=str(i), values=self.light_row(i, row))
        self.light_index = 0
        self.light_table.selection_set("0")
        self.fill_light_editor(0)
        self.filling = False
        self.resolution_axis = "width"
        self.source_note.configure(text=self.source)
        self.mark_edited()

    @staticmethod
    def light_row(index, values):
        return f"L{index + 1}", *(values[key] for key in ("x_mm", "y_mm", "z_mm", "intensity_w_sr"))

    def fill_light_editor(self, index):
        self.light_index = index
        self.filling = True
        for key, value in self.light_values[index].items():
            self.light_fields[key].set(value)
        self.filling = False

    def select_light(self, _event=None):
        selected = self.light_table.selection()
        if selected and not self.busy and not self.filling:
            self.fill_light_editor(int(selected[0]))

    def light_edited(self, key, *_trace_args):
        if self.filling:
            return
        values = self.light_values[self.light_index]
        values[key] = self.light_fields[key].get()
        self.light_table.item(str(self.light_index), values=self.light_row(self.light_index, values))
        self.mark_edited()

    def mark_edited(self, _key=None, *_trace_args):
        if self.filling:
            return
        # 修改任意字段后，上一批结果仍可查看，但禁止把它作为当前参数的结果导出。
        self.fresh = False
        self.export_button.state(["disabled"])
        self.status.set("Параметры изменены. Требуется повторный расчёт.")
        self.result_note.set("Показан предыдущий расчёт." if self.result else "Ожидание расчёта")

    def scene_edited(self, key, *_trace_args):
        if self.filling:
            return
        self.mark_edited()
        if key not in ("width_mm", "height_mm", "width_px", "height_px"):
            return
        if key.endswith("_px"):
            self.resolution_axis = "width" if key == "width_px" else "height"
        axis = self.resolution_axis
        other = "height" if axis == "width" else "width"
        try:
            sizes = [parse_number(self.scene_fields[f"{name}_mm"].get(), name) for name in (axis, other)]
            fixed = parse_number(self.scene_fields[f"{axis}_px"].get(), axis, integer=True)
        except ValueError:
            return
        matched = matching_resolution(*sizes, fixed)
        if matched is None:
            return
        var = self.scene_fields[f"{other}_px"]
        if var.get() != str(matched):
            self.filling = True
            var.set(str(matched))
            self.filling = False
            name = "Hres" if other == "height" else "Wres"
            self.status.set(f"Параметры изменены. {name} = {matched} для квадратного пикселя.")

    def collect(self):
        # Lab3 проверяет диапазоны и геометрию, Lab4 дополнительно сверяет оба явных размера растра.
        p = {key: parse_number(self.scene_fields[key].get(), label, integer=key.endswith("_px"),
                               optional=key == "screen_distance_mm") for key, label in GEOMETRY + CAMERA}
        direction = tuple(p.pop(axis) for axis in ("dx", "dy", "dz"))
        height = p.pop("height_px")
        lights = []
        light_rgb = []
        for i, (original, row) in enumerate(zip(self.base_scene.lights, self.light_values), start=1):
            data = {key: parse_number(row[key], f"L{i}, {label}") for key, label in LIGHT}
            axis = tuple(data.pop(key) for key in ("ax", "ay", "az"))
            light_rgb.append([data.pop(key) for key in "RGB"])
            lights.append(replace(original, axis=axis, **data))
        kd_rgb = [parse_number(self.kd_fields[key].get(), label) for key, label in MATERIAL]
        scene = replace(self.base_scene, direction=direction, lights=tuple(lights), **p)
        if not (200 <= height <= 800):
            raise ValueError("Разрешение Hres должно быть в диапазоне от 200 до 800 пикселей.")
        validate(scene)
        if height != scene.height_px:
            raise ValueError("Пиксели изображения должны быть квадратными. Проверьте Wres и Hres.")
        return scene, light_rgb, kd_rgb

    def choose_json(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("Сцена JSON", "*.json")])
        if path:
            self.open_json(path)

    def open_json(self, path):
        try:
            scene, light_rgb, kd_rgb = load_scene_json(path)
        except (OSError, ValueError, TypeError) as error:
            self.status.set(f"Ошибка загрузки JSON. {error}")
            return
        self.base_scene, self.base_light_rgb, self.base_kd_rgb = scene, light_rgb, kd_rgb
        self.json_source = self.source = f"JSON: {Path(path).name}"
        self.reset_fields()

    def write_json(self):
        try:
            settings = self.collect()
            path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".json",
                                                filetypes=[("Сцена JSON", "*.json")])
            if path:
                save_scene_json(path, *settings)
                self.status.set(f"Параметры сохранены в {Path(path).name}.")
        except (ValueError, OSError) as error:
            self.status.set(f"Ошибка сохранения JSON. {error}")

    def start(self):
        try:
            settings = self.collect()
        except ValueError as error:
            self.status.set(f"Ошибка ввода. {error}")
            return
        # Численный расчёт выполняется в рабочем потоке. Tk обновляется только в главном потоке.
        self.fresh = False
        self.set_busy(True)
        self.result_note.set("Выполняется расчёт")
        self.status.set("Восстановление спектров и расчёт трёх изображений…")
        future = self.executor.submit(run, self.case, *settings, source=self.json_source)
        self.root.after(40, self.finish, future)

    def set_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.run_button.configure(state=state)
        self.case_picker.configure(state="disabled" if busy else "readonly")
        self.export_button.configure(state="normal" if not busy and self.fresh else "disabled")
        for editor in (*self.editors, *self.action_buttons):
            editor.configure(state=state)
        if not busy:
            self.light_table.selection_set(str(self.light_index))

    def finish(self, future):
        if not future.done():
            self.root.after(40, self.finish, future)
            return
        try:
            result = future.result()
        except (ValueError, RuntimeError) as error:
            self.set_busy(False)
            self.result_note.set("Показан предыдущий расчёт." if self.result else "Расчёт отклонён")
            self.status.set(f"Ошибка расчёта. {error}")
            return
        # Один снимок результата обновляет все вкладки, экспорт и отметку о свежести.
        self.result = result
        self.fresh = True
        self.set_busy(False)
        self.refresh_results()
        metadata = result["metadata"]
        standard = "Сравнение с ЛР3" if metadata["mode"] == "standard" else "Пользовательские параметры"
        p = metadata["parameters"]
        note = f"{standard} · {p['width_px']} × {p['height_px']} пикс."
        if not metadata["rgb_target_matches_reference"]:
            note += " · image_1 — исходные спектры, image_2 и image_A — изменённые цвета."
        self.result_note.set(note)
        residual = max(item["rgb_max_error"] for item in metadata["spectral_metrics"])
        self.status.set(f"Расчёт готов. Максимальная невязка CIE RGB = {residual:.3g}.")

    def save_results(self):
        if self.fresh and self.result:
            path = filedialog.askdirectory(parent=self.root, title="Каталог результатов")
            if path:
                try:
                    export(self.result, path)
                except (OSError, ValueError) as error:
                    self.status.set(f"Ошибка экспорта. {error}")
                else:
                    self.status.set(f"Результаты сохранены в {path}.")

    def build_results(self, parent):
        ttk.Label(parent, text="Результаты расчёта", style="Section.TLabel").pack(anchor="w")
        note = ttk.Label(parent, textvariable=self.result_note, style="Secondary.TLabel",
                         justify="left", wraplength=740)
        note.pack(anchor="w", pady=(2, 7))
        self.tabs = ttk.Notebook(parent)
        self.tabs.pack(fill="both", expand=True)
        self.tabs.enable_traversal()
        pages = []
        for title in ("Цветные изображения", "Тона серого", "Спектры источников",
                      "Спектр отражения", "Абсолютная яркость", "Погрешности и таблицы"):
            page = ttk.Frame(self.tabs, padding=10)
            self.tabs.add(page, text=title)
            pages.append(page)
        self.images_page, self.gray_page, self.lights_page, self.kd_page, self.brightness_page, self.errors_page = pages
        self.image_views = [self.image_view(page, gray) for page, gray in ((self.images_page, False),
                                                                          (self.gray_page, True))]
        self.light_picker = ttk.Combobox(self.lights_page, state="readonly", width=13)
        self.light_picker.pack(anchor="w")
        self.light_picker.bind("<<ComboboxSelected>>", self.show_light)
        self.light_chart = self.spectrum_view(self.lights_page)
        self.kd_chart = self.spectrum_view(self.kd_page)

        ttk.Label(self.brightness_page, text="Контрольные точки, кд/м²", style="Section.TLabel").pack(anchor="w")
        frame, self.point_table = table(self.brightness_page, ("Точка", "X, мм", "Y, мм", "Z, мм", *METHODS),
                                        (64, 65, 65, 65, 88, 88, 88), 3)
        frame.pack(fill="x", pady=(4, 14))
        ttk.Label(self.brightness_page, text="Экстремумы с учётом теней, кд/м²",
                  style="Section.TLabel").pack(anchor="w")
        frame, self.extrema_table = table(self.brightness_page, ("Метод", "Видимый мин.", "Видимый макс.",
                                                "Вся сфера, мин.", "Вся сфера, макс."), (83, 106, 106, 117, 117), 3)
        frame.pack(fill="x", pady=(4, 7))
        ttk.Label(self.brightness_page, text="Фон исключён. Вся сфера: сетка 181 × 360.",
                  style="Secondary.TLabel").pack(anchor="w")

        ttk.Label(self.errors_page, text="Попарные ошибки на сфере", style="Section.TLabel").pack(anchor="w")
        frame, self.pairs_table = table(self.errors_page, ("Пара", "MAE, 8 бит", "RMSE, 8 бит",
                                        "RMSE, CIE RGB", "RMSE, кд/м²"), (120, 87, 87, 105, 100), 3)
        frame.pack(fill="x", pady=(4, 10))
        self.data_picker = ttk.Combobox(self.errors_page, state="readonly", width=13)
        self.data_picker.pack(anchor="w")
        self.data_picker.bind("<<ComboboxSelected>>", self.show_samples)
        self.data_note = ttk.Label(self.errors_page, style="Secondary.TLabel", justify="left")
        self.data_note.pack(fill="x", pady=4)
        frame, self.spectrum_table = table(self.errors_page, ("нм", "Исходный", "Восстановленный", "|Ошибка|"),
                                           (62, 128, 128, 128), 9)
        frame.pack(fill="both", expand=True)

    def image_view(self, page, gray):
        picker = ttk.Combobox(page, values=VIEWS, state="readonly", width=32)
        picker.current(0)
        picker.pack(anchor="w")
        figure = Figure(figsize=(7, 3.2), facecolor=PAPER, layout="constrained")
        canvas = FigureCanvasTkAgg(figure, master=page)
        canvas.get_tk_widget().pack(fill="both", expand=True, pady=(8, 0))
        ttk.Label(page, text="image_1 — ЛР3, спектр    image_2 — ЛР3, RGB    image_A — ЛР4, восстановленный спектр",
                  style="Secondary.TLabel", wraplength=680).pack(anchor="w", pady=(4, 0))
        view = (picker, figure, canvas, gray)
        picker.bind("<<ComboboxSelected>>", lambda _: self.show_images(view))
        return view

    def spectrum_view(self, page):
        figure = Figure(figsize=(6, 3.2), layout="constrained")
        canvas = FigureCanvasTkAgg(figure, master=page)
        canvas.get_tk_widget().pack(fill="both", expand=True, pady=(6, 0))
        note = ttk.Label(page, justify="left", style="Secondary.TLabel", wraplength=740)
        note.pack(anchor="w", pady=5)
        return figure, canvas, note

    def show_images(self, view):
        if self.result is None:
            return
        picker, figure, canvas, gray = view
        key = "grays" if gray else "images"
        if picker.current() == 1:
            key += "_max_y"
        figure.clear()
        for ax, image, name in zip(figure.subplots(1, 3), self.result[key], METHODS):
            if gray:
                ax.imshow(image, cmap="gray", vmin=0, vmax=255)
            else:
                ax.imshow(image)
            ax.set_title(name, loc="left")
            ax.set_axis_off()
        canvas.draw_idle()

    def refresh_results(self):
        m = self.result["metadata"]
        keys = tuple(self.result["spectra"])
        for picker, values in ((self.light_picker, keys[:-1]),
                               (self.data_picker, (*keys[:-1], "Отражение Kd"))):
            previous = picker.current()
            picker.configure(values=values)
            picker.current(max(0, min(previous, len(values) - 1)))
        for view in self.image_views:
            self.show_images(view)
        self.show_light()
        self.show_spectrum(self.kd_chart, "Kd")
        self.show_samples()
        set_rows(self.point_table, (tuple(row[k] for k in ("point", "x_mm", "y_mm", "z_mm")) +
                                    tuple(row[f"{method}_cd_m2"] for method in METHODS)
                                    for row in m["points"]))
        set_rows(self.extrema_table, (row.values() for row in m["extrema"]))
        set_rows(self.pairs_table, ((f"{row['left']} / {row['right']}", row["monitor_8bit"]["mae"],
                                     row["monitor_8bit"]["rmse"], row["rgb_absolute"]["rmse"],
                                     row["luminance_cd_m2"]["rmse"]) for row in m["pairs"]))

    def show_light(self, _event=None):
        self.show_spectrum(self.light_chart, self.light_picker.get())

    def spectrum_text(self, name):
        metric = next(item for item in self.result["metadata"]["spectral_metrics"] if item["name"] == name)
        lines = []
        for label, key in (("Исходный RGB", "rgb_original"), ("Входной RGB", "rgb_target"),
                           ("Обратный RGB", "rgb_reconstructed")):
            lines.append(f"{label} = ({', '.join(map(number, metric[key]))})")
        e = metric["spectrum_error"]
        lines.append(f"MAE = {e['mae']:.4g}   RMSE = {e['rmse']:.4g}   |ΔRGB|макс. = {metric['rgb_max_error']:.3g}")
        if name != "Kd":
            lines.extend((
                f"Осевая сила {metric['intensity_original_w_sr']:.8g} → "
                f"{metric['intensity_reconstructed_w_sr']:.8g} Вт/ср   |ΔI| = {metric['intensity_absolute_error_w_sr']:.3g} Вт/ср",
                f"Мощность {metric['power_original_w']:.8g} → {metric['power_reconstructed_w']:.8g} Вт   "
                f"|ΔP| = {metric['power_absolute_error_w']:.3g} Вт   |ΔI|/I = {metric['integral_relative_error']:.3g}",
            ))
        return "\n".join(lines)

    def show_spectrum(self, chart, name):
        if self.result is None:
            return
        figure, canvas, note = chart
        wavelengths = self.result["metadata"]["wavelengths_nm"]
        figure.clear()
        draw_spectrum(figure.subplots(), wavelengths, self.result["spectra"][name], name)
        note.configure(text=self.spectrum_text(name))
        canvas.draw_idle()

    def show_samples(self, _event=None):
        if self.result is None:
            return
        name = tuple(self.result["spectra"])[self.data_picker.current()]
        wavelengths = self.result["metadata"]["wavelengths_nm"]
        original, recovered = self.result["spectra"][name]
        set_rows(self.spectrum_table, ((int(w), a, b, abs(b - a)) for w, a, b in zip(wavelengths, original, recovered)))
        unit = "Коэффициент отражения, безразмерный" if name == "Kd" else "Осевая спектральная сила, Вт/(ср·нм)"
        self.data_note.configure(text=unit + "\n" + self.spectrum_text(name))

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def launch():
    root = tk.Tk()
    LabApp(root)
    root.mainloop()
