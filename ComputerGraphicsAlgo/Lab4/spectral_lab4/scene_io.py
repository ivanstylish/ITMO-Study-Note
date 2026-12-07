"""场景 JSON、表单数值和输出目录校验。"""
from dataclasses import asdict
import json
import math
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from . import LAB3
from lab3_color_sphere.color_conversion import scene_rgb
from lab3_color_sphere.spectral import parameters_from_dict


def parse_number(value, label, integer=False, optional=False):
    """读取俄语小数逗号，必填项拒绝空白、非数值和非有限值。"""
    value = value.strip().replace(",", ".")
    if not value and optional:
        return None
    try:
        number = float(value)
    except ValueError as error:
        raise ValueError(f"{label}: введите число.") from error
    if not math.isfinite(number):
        raise ValueError(f"{label}: требуется конечное число.")
    if integer and not number.is_integer():
        raise ValueError(f"{label}: требуется целое число.")
    return int(number) if integer else number


def matching_resolution(size, other_size, pixels):
    """只在另一轴能得到 200–800 的整数像素时联动分辨率。"""
    if not (100 <= size <= 10000 and 100 <= other_size <= 10000 and 200 <= pixels <= 800):
        return None
    ideal = pixels * other_size / size
    matched = round(ideal)
    if 200 <= matched <= 800 and math.isclose(size / pixels, other_size / matched,
                                              abs_tol=1e-10, rel_tol=1e-10):
        return matched
    return None


def output_path(path):
    path = Path(path).resolve()
    if path.is_relative_to(LAB3.resolve()):
        raise ValueError("Для записи выберите каталог вне ЛР 3.")
    return path


def load_scene_json(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("JSON сцены должен быть объектом.")
    parameters = data.get("parameters", data)
    if not isinstance(parameters, dict):
        raise ValueError("Поле parameters должно быть объектом.")
    scene = parameters_from_dict(parameters)
    # Lab3 自动推导 Hres，显式存入 JSON 的高度也必须与推导值相符。
    height = parameters.get("height_px", scene.height_px)
    if type(height) is not int or height != scene.height_px:
        raise ValueError("Hres в JSON должен быть целым и соответствовать квадратному пикселю.")
    original_kd, original_lights = scene_rgb(scene)
    targets = data.get("rgb_targets", {})
    if not isinstance(targets, dict):
        raise ValueError("Поле rgb_targets должно быть объектом.")
    try:
        light_rgb = np.asarray(targets.get("lights", original_lights), dtype=float)
        kd_rgb = np.asarray(targets.get("reflectance", original_kd), dtype=float)
    except (TypeError, ValueError) as error:
        raise ValueError("Требуются числовые координаты CIE RGB.") from error
    if (light_rgb.shape != (len(scene.lights), 3) or kd_rgb.shape != (3,)
            or not np.all(np.isfinite(light_rgb)) or not np.all(np.isfinite(kd_rgb))):
        raise ValueError("Требуется по три конечные координаты CIE RGB на источник и материал.")
    return scene, light_rgb, kd_rgb


def save_scene_json(path, scene, light_rgb, kd_rgb):
    path = output_path(path)
    data = dict(parameters=asdict(scene),
                rgb_targets=dict(lights=np.asarray(light_rgb).tolist(),
                                 reflectance=np.asarray(kd_rgb).tolist()))
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    # 在目标目录写好完整 JSON，再替换目标，保留原始谱作为独立参考。
    with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(text + "\n")
        except OSError:
            file.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
