"""验证绝对数值、数据来源、表单边界、文件导出和真实 Tk 交互。"""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from spectral_lab4 import LAB3
from spectral_lab4.experiment import CASES, METHODS, load_case, run
from spectral_lab4.output import export
from spectral_lab4.reconstruction import recover_light, recover_reflectance
from spectral_lab4.scene_io import load_scene_json, matching_resolution, parse_number, save_scene_json
from lab3_color_sphere.color_conversion import CIE_RGB_TO_XYZ, XYZ_TO_CIE_RGB, scene_rgb, spectrum_to_rgb
from lab3_color_sphere.spectral import load_tables, normalize_spd


class NumericalChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {case: run(case) for case in CASES}

    def test_direct_entry_from_another_directory(self):
        # 复现 IDE 的“运行当前文件”，工作目录不需要是 Lab4。
        script = Path(__file__).resolve().parent / "spectral_lab4" / "__main__.py"
        result = subprocess.run([sys.executable, str(script), "--help"], cwd=LAB3.parent,
                                capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        self.assertIn(b"--no-gui", result.stdout)

    def test_spectra_and_integrals(self):
        tables = load_tables()
        np.testing.assert_array_equal(tables.wavelengths, np.arange(380, 781, 10))
        np.testing.assert_array_equal(tables.weights, [5, *([10] * 39), 5])
        np.testing.assert_allclose(XYZ_TO_CIE_RGB @ CIE_RGB_TO_XYZ, np.eye(3), atol=1e-14)
        for case, result in self.results.items():
            with self.subTest(case=case):
                source, _ = load_case(case)
                m = result["metadata"]
                kd_rgb, light_rgb = scene_rgb(source)
                for i, light in enumerate(source.lights):
                    original, recovered = result["spectra"][f"L{i+1}"]
                    self.assertTrue(np.all(np.isfinite(recovered)))
                    self.assertEqual(len(recovered), 41)
                    self.assertGreaterEqual(recovered.min(), 0)
                    self.assertFalse(np.allclose(original, recovered))
                    np.testing.assert_allclose(original, light.intensity_w_sr * normalize_spd(light.spectrum))
                    np.testing.assert_allclose(spectrum_to_rgb(recovered / light.intensity_w_sr),
                                               light_rgb[i], rtol=0, atol=3e-6)
                    self.assertAlmostEqual(float(5 * (original[:-1] + original[1:]).sum()), light.intensity_w_sr)
                    intensity = float(5 * (recovered[:-1] + recovered[1:]).sum())
                    self.assertAlmostEqual(m["spectral_metrics"][i]["intensity_reconstructed_w_sr"], intensity)
                    self.assertAlmostEqual(m["spectral_metrics"][i]["power_reconstructed_w"], np.pi * intensity)
                original, kd = result["spectra"]["Kd"]
                self.assertEqual(kd.shape, (41,))
                self.assertTrue(np.all((kd >= 0) & (kd <= 1)))
                np.testing.assert_allclose(spectrum_to_rgb(tables.d65 * kd) / spectrum_to_rgb(tables.d65),
                                           kd_rgb, atol=2e-8, rtol=0)
                if case == "color_green":
                    self.assertFalse(np.allclose(original, kd))
                else:
                    np.testing.assert_allclose(kd, np.ones(41), atol=1e-9)

    def test_archived_scene_and_absolute_luminance(self):
        for case, result in self.results.items():
            with self.subTest(case=case):
                m = result["metadata"]
                archive = json.loads((LAB3.parent / m["source"]).read_text(encoding="utf-8"))
                self.assertEqual(m["xyz_to_cie_rgb"], archive["XYZ_TO_CIE_RGB"])
                self.assertEqual(m["parameters"]["model"], archive["parameters"]["model"])
                self.assertEqual(m["visible_pixel_count"], archive["statistics"]["visible_pixel_count"])
                for i, row in enumerate(m["points"]):
                    point = archive["control_points"][i]
                    np.testing.assert_allclose([row[k] for k in ("x_mm", "y_mm", "z_mm")],
                                               [point[k] for k in ("x_mm", "y_mm", "z_mm")])
                if case == "color_green":
                    for i, name in enumerate(METHODS[:2]):
                        extrema = m["extrema"][i]
                        reference = archive["statistics"][f"luminance_{i+1}_cd_m2"]
                        self.assertAlmostEqual(extrema["visible_max_cd_m2"], reference["maximum"])
                        self.assertAlmostEqual(extrema["visible_min_cd_m2"], reference["minimum"])
                        for row, point in zip(m["points"], archive["control_points"]):
                            baseline = 683 * (CIE_RGB_TO_XYZ @ [point[f"rgb{i+1}_{c}"] for c in "RGB"])[1]
                            self.assertAlmostEqual(row[f"{name}_cd_m2"], baseline)
                else:
                    np.testing.assert_array_equal(result["images"][0], result["images"][1])
                self.assertEqual(len(m["pairs"]), 3)
                self.assertEqual(result["images"].shape, (3, 600, 600, 3))

    def test_infeasible_target_and_bounds(self):
        light = recover_light((-1, -1, -1))
        self.assertTrue(np.all(np.isfinite(light) & (light >= 0)))
        self.assertGreater(np.max(np.abs(spectrum_to_rgb(light) + 1)), 0.1)
        kd = recover_reflectance((2, 2, 2))
        self.assertTrue(np.all((kd >= 0) & (kd <= 1)))
        tables = load_tables()
        back = spectrum_to_rgb(tables.d65 * kd) / spectrum_to_rgb(tables.d65)
        self.assertGreater(np.max(np.abs(back - 2)), .9)
        with self.assertRaises(ValueError):
            recover_light((1, 0, np.nan))
        with self.assertRaises(ValueError):
            recover_reflectance(0.5)

    def test_export_matches_calculation(self):
        result = self.results["color_green"]
        scratch = Path(__file__).resolve().parent / ".tmp"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as working:
            path = Path(working)
            export(result, path)
            for key, suffix in (("images", ""), ("images_max_y", "_maxY"),
                                ("grays", "_gray"), ("grays_max_y", "_maxY_gray")):
                for name, image in zip(METHODS, result[key]):
                    with Image.open(path / f"{name}{suffix}.png") as file:
                        np.testing.assert_array_equal(np.array(file), image)
            for name, (original, rebuilt) in result["spectra"].items():
                with (path / f"spectrum_{name}.csv").open(encoding="utf-8-sig", newline="") as file:
                    rows = list(csv.DictReader(file))
                self.assertEqual([int(row["wavelength_nm"]) for row in rows], list(range(380, 781, 10)))
                np.testing.assert_array_equal([float(row["original"]) for row in rows], original)
                np.testing.assert_array_equal([float(row["reconstructed"]) for row in rows], rebuilt)
                np.testing.assert_array_equal([float(row["absolute_error"]) for row in rows],
                                              np.abs(rebuilt - original))
            stored = json.loads((path / "results.json").read_text(encoding="utf-8"))
            for key in ("points", "extrema", "pairs", "spectral_metrics"):
                self.assertEqual(stored[key], result["metadata"][key])

    def test_infeasible_target_blocks_render(self):
        # 物理边界不允许白参考亮度翻倍，必须在渲染前报告残差。
        with patch("spectral_lab4.experiment.calculate") as render:
            with self.assertRaisesRegex(ValueError, r"Kd:.*Kd ≤ 1.*ΔRGB"):
                run("white_white", kd_rgb=(2, 2, 2))
            render.assert_not_called()

    def test_numbers_and_square_pixels(self):
        self.assertEqual(parse_number("0,01", "I₀"), 0.01)
        for value in ("", "abc", "NaN", "inf", "200.5"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_number(value, "Wres", integer=True)
        for size in (100, 10000):
            for pixels in (200, 800):
                self.assertEqual(matching_resolution(size, size, pixels), pixels)
        self.assertEqual(matching_resolution(1500, 1200, 600), 480)
        self.assertEqual(matching_resolution(1200, 1500, 400), 500)
        for args in ((1200, 1199, 600), (1200, 2400, 600), (99, 99, 300), (1200, 1200, 801)):
            self.assertIsNone(matching_resolution(*args))


def check_gui(screenshots=None):
    import tkinter as tk

    from spectral_lab4 import gui
    from spectral_lab4.gui import LabApp

    root = tk.Tk()
    app = LabApp(root)

    def wait():
        deadline = time.monotonic() + 15
        while app.busy:
            root.update()
            if time.monotonic() > deadline:
                raise TimeoutError("GUI calculation did not finish")
            time.sleep(.025)
        root.update()

    def capture(filename):
        if screenshots is None:
            return
        import ctypes
        from PIL import ImageGrab

        root.update()
        window = ctypes.windll.user32.GetParent(root.winfo_id())
        ImageGrab.grab(window=window).convert("RGB").save(screenshots / filename)

    try:
        wait()
        assert app.result["metadata"]["case"] == "white_white", app.status.get()
        assert app.result["metadata"]["mode"] == "standard"
        app.case_picker.current(2)
        app.case_picker.event_generate("<<ComboboxSelected>>")
        wait()
        baseline = app.result
        assert baseline["metadata"]["case"] == "color_green"
        # 检查真实控件、两个光谱页和 780 nm 端点。
        app.tabs.select(app.lights_page)
        app.light_picker.current(1)
        app.light_picker.event_generate("<<ComboboxSelected>>")
        capture("final_gui_lights.png")
        assert app.light_chart[0].axes[0].lines[1].get_xdata()[-1] == 780
        assert "Вт/ср" in app.light_chart[2]["text"]
        app.tabs.select(app.errors_page)
        app.data_picker.current(2)
        app.data_picker.event_generate("<<ComboboxSelected>>")
        root.update()
        items = app.spectrum_table.get_children()
        assert len(items) == 41
        assert int(app.spectrum_table.item(items[-1], "values")[0]) == 780
        assert app.kd_chart[0].axes[0].lines[1].get_xdata()[-1] == 780
        capture("final_gui_errors.png")
        app.tabs.select(app.images_page)
        capture("final_gui_images.png")
        app.tabs.select(app.gray_page)
        picker, figure, _, _ = app.image_views[1]
        picker.current(1)
        picker.event_generate("<<ComboboxSelected>>")
        root.update()
        np.testing.assert_array_equal(figure.axes[2].images[0].get_array(), baseline["grays_max_y"][2])
        app.tabs.select(app.brightness_page)
        for check in (app.point_table, app.extrema_table, app.pairs_table):
            assert len(check.get_children()) == 3
        root.geometry("1180x695")
        app.tabs.select(app.kd_page)
        root.update()
        capture("final_gui_minimum.png")

        # 修改几何、观察方向、光源和 RGB 后，未重算的结果禁止导出。
        for key, value in (("width_mm", "99"), ("height_mm", "10001"), ("width_px", "199"),
                           ("height_px", "801"), ("radius_mm", "650"),
                           ("width_mm", "1201"), ("dz", "0")):
            var = app.scene_fields[key]
            old = var.get()
            var.set(value)
            app.run_button.invoke()
            assert "Ошибка ввода" in app.status.get(), (key, app.status.get())
            assert app.export_button.instate(["disabled"])
            var.set(old)
        for key, value in (("intensity_w_sr", "0"), ("intensity_w_sr", "10001"), ("z_mm", "-10001"), ("az", "0")):
            var = app.light_fields[key]
            old = var.get()
            var.set(value)
            app.run_button.invoke()
            assert "Ошибка ввода" in app.status.get(), (key, app.status.get())
            var.set(old)

        app.kd_fields["R"].set("2")
        app.run_button.invoke()
        wait()
        assert "Ошибка расчёта" in app.status.get() and "Kd" in app.status.get()
        assert app.result is baseline and app.export_button.instate(["disabled"])
        app.reset_fields()
        app.scene_fields["width_mm"].set("1500")
        assert app.scene_fields["height_px"].get() == "480"
        app.scene_fields["height_px"].set("400")
        assert app.scene_fields["width_px"].get() == "500"
        app.scene_fields["dx"].set("0,015")
        app.light_fields["x_mm"].set("-590")
        app.light_fields["intensity_w_sr"].set("150")
        for channel in "RGB":
            variable = app.kd_fields[channel]
            variable.set(str(.8 * float(variable.get())))
        app.run_button.invoke()
        wait()
        changed = app.result["metadata"]
        assert changed["mode"] == "custom" and not changed["rgb_target_matches_reference"]
        assert "image_1 — исходные спектры" in app.result_note.get()
        assert (changed["parameters"]["width_px"], changed["parameters"]["height_px"]) == (500, 400)
        assert changed["parameters"]["lights"][0]["x_mm"] == -590
        assert changed["parameters"]["lights"][0]["intensity_w_sr"] == 150
        assert changed["points"][0]["image_A_cd_m2"] != baseline["metadata"]["points"][0]["image_A_cd_m2"]

        # 按钮经由真实 Tk 事件运行，测试用脚本提供文件对话框的路径。
        scratch = Path(__file__).resolve().parent / ".tmp"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as working:
            path = Path(working)
            config = path / "scene.json"
            with patch.object(gui.filedialog, "asksaveasfilename", return_value=str(config)):
                app.action_buttons[3].invoke()
            scene, rgb, kd = load_scene_json(config)
            assert scene.width_px == 500 and scene.height_px == 400
            assert rgb[1, 0] < 0
            np.testing.assert_array_equal(kd, changed["rgb_targets"]["reflectance"])
            with patch.object(gui.filedialog, "askdirectory", return_value=str(path / "export")):
                app.export_button.invoke()
            out = json.loads((path / "export/results.json").read_text(encoding="utf-8"))
            assert out["points"] == changed["points"]
            with Image.open(path / "export/image_A_gray.png") as file:
                np.testing.assert_array_equal(np.asarray(file), app.result["grays"][2])
            with patch.object(gui.filedialog, "askopenfilename", return_value=str(config)):
                app.action_buttons[2].invoke()
            assert app.export_button.instate(["disabled"])
            app.run_button.invoke()
            wait()
            assert app.result["metadata"]["source"] == "JSON: scene.json"
            assert app.result["metadata"]["points"] == changed["points"]
            with unittest.TestCase().assertRaises(ValueError):
                save_scene_json(LAB3 / "new_scene.json", scene, rgb, kd)
        print("GUI OK: six views, limits, square pixels, RGB residual, recalculation, JSON and export")
    finally:
        app.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gui", action="store_true")
    parser.add_argument("--screenshots", type=Path)
    options = parser.parse_args()
    if options.gui:
        if options.screenshots:
            options.screenshots.mkdir(parents=True, exist_ok=True)
        check_gui(options.screenshots)
    else:
        unittest.main(argv=[__file__], verbosity=2)
