"""复用 Lab3 场景，重建光谱并计算三条渲染路径。"""
from dataclasses import asdict, replace
from itertools import combinations
import json

import numpy as np

from . import LAB3
from .reconstruction import SMOOTHNESS, recover_light, recover_reflectance
from lab3_color_sphere.color_conversion import (
    CIE_RGB_TO_XYZ, LINEAR_SRGB_TO_XYZ, XYZ_TO_CIE_RGB, XYZ_TO_LINEAR_SRGB, scene_rgb,
    spectrum_to_rgb, spectrum_to_xyz, srgb_decode, srgb_encode,
)
from lab3_color_sphere.geometry import geometry_factors, validate
from lab3_color_sphere.rendering import calculate
from lab3_color_sphere.spectral import load_parameters, load_tables, normalize_spd

CASES = {
    "white_white": "Белый свет и белая сфера",
    "color_white": "Цветной свет и белая сфера",
    "color_green": "Цветной свет и цветная сфера",
}
METHODS = ("image_1", "image_2", "image_A")
RGB_TOLERANCE = 1e-4


def load_case(case):
    if case not in CASES:
        raise ValueError(f"Неизвестный вариант: {case}")
    archived = "white" if case == "white_white" else "colored"
    source = f"lab3_color_sphere/results/{archived}/results.json"
    scene = load_parameters(LAB3 / source)
    if case != "color_green":
        # Lab3 两个归档都是绿球，仅在白球对照场景中替换原始反射材料。
        scene = replace(scene, reflectance=(1.0,) * len(load_tables().wavelengths))
    return scene, "Lab3/" + source


def errors(delta):
    return dict(mae=float(np.abs(delta).mean()), rmse=float(np.sqrt(np.mean(delta ** 2))))


def spectral_metrics(name, original, recovered, source_rgb, target_rgb, back_rgb, weights=None):
    delta = back_rgb - target_rgb
    result = dict(name=name, spectrum_error=errors(recovered - original),
                  rgb_original=source_rgb.tolist(), rgb_target=target_rgb.tolist(),
                  rgb_reconstructed=back_rgb.tolist(), rgb_max_error=float(np.abs(delta).max()),
                  rgb_error=errors(delta))
    if weights is not None:
        # 波长积分为轴向辐射强度，乘半球余弦的角积分 π 才得到辐射功率。
        before, after = float(original @ weights), float(recovered @ weights)
        result.update(
            intensity_original_w_sr=before, intensity_reconstructed_w_sr=after,
            intensity_absolute_error_w_sr=abs(after - before),
            integral_relative_error=abs(after - before) / before,
            power_original_w=np.pi * before, power_reconstructed_w=np.pi * after,
            power_absolute_error_w=np.pi * abs(after - before),
        )
    return result


def monitor_image(linear, gain):
    return np.rint(255 * srgb_encode(linear * gain)).astype(np.uint8)


def display_grays(images):
    """沿用 Lab3 的显示灰度转换：反解 sRGB，计算线性 Y，再编码。"""
    luminance = srgb_decode(images / 255) @ LINEAR_SRGB_TO_XYZ[1]
    return monitor_image(luminance, 1)


def run(case, scene=None, light_rgb=None, kd_rgb=None, *, source=None):
    preset, archive = load_case(case)
    scene = preset if scene is None else scene
    validate(scene)
    tables = load_tables()
    # 两类输入色都来自场景正向转换，只有用户明确编辑时才替换目标坐标。
    original_kd_rgb, original_light_rgb = scene_rgb(scene, tables)
    light_rgb = np.asarray(original_light_rgb if light_rgb is None else light_rgb, dtype=float)
    kd_rgb = np.asarray(original_kd_rgb if kd_rgb is None else kd_rgb, dtype=float)
    if light_rgb.shape != original_light_rgb.shape:
        raise ValueError("Для каждого источника требуется тройка CIE RGB")

    light_spectra = np.array([recover_light(rgb, tables) for rgb in light_rgb])
    kd = recover_reflectance(kd_rgb, tables)
    original_lights = np.array([normalize_spd(light.spectrum, tables) for light in scene.lights])
    intensities = np.array([light.intensity_w_sr for light in scene.lights])
    absolute_lights = original_lights * intensities[:, None]
    absolute_recovered = light_spectra * intensities[:, None]
    reflectance = np.asarray(scene.reflectance)
    white_rgb = spectrum_to_rgb(tables.d65, tables)
    spectra = {
        f"L{i+1}": (absolute_lights[i], absolute_recovered[i])
        for i in range(len(scene.lights))
    }
    spectra["Kd"] = (reflectance, kd)
    metrics = [spectral_metrics(f"L{i+1}", absolute_lights[i], absolute_recovered[i],
                               original_light_rgb[i], light_rgb[i],
                               spectrum_to_rgb(light_spectra[i], tables), tables.weights)
               for i in range(len(scene.lights))]
    metrics.append(spectral_metrics("Kd", reflectance, kd, original_kd_rgb, kd_rgb,
                                    spectrum_to_rgb(tables.d65 * kd, tables) / white_rgb))

    # 恢复结果要同时符合物理边界、颜色拟合容差以及光源的绝对强度尺度。
    # 在耗时的球面渲染前报告残差，避免把不可接受的近似当作新结果。
    for metric in metrics:
        residual = metric["rgb_max_error"]
        integral_error = metric.get("integral_relative_error", 0)
        if residual > RGB_TOLERANCE or integral_error > RGB_TOLERANCE:
            bounds = ("0 ≤ Kd ≤ 1" if metric["name"] == "Kd"
                      else f"S ≥ 0, ∫S dλ ≈ 1, |ΔI|/I = {integral_error:.3g}")
            raise ValueError(f"{metric['name']}: не удалось восстановить спектр в пределах "
                             f"допуска {RGB_TOLERANCE:g} ({bounds}, |ΔRGB|макс. = {residual:.3g}).")

    reference = calculate(scene)
    mask = reference["mask"]
    factors = geometry_factors(reference["points"][mask], scene)
    # 几何因子已经包含 I₀、距离衰减、余弦和 1/π，光谱计算不再乘一次强度。
    reflected_original = original_lights * reflectance
    reflected_recovered = light_spectra * kd
    spectral_a = factors @ reflected_recovered
    xyz_a = spectrum_to_xyz(spectral_a, tables)
    direct_light_rgb = light_rgb * kd_rgb
    rgb = np.stack((reference["rgb1"][mask], factors @ direct_light_rgb, xyz_a @ XYZ_TO_CIE_RGB.T))
    xyz = np.stack((reference["xyz"][mask], rgb[1] @ CIE_RGB_TO_XYZ.T, xyz_a))
    luminance = 683 * xyz[..., 1]
    # 绝对亮度在显示前计算。主图共用曝光，另一组图各自按最大 Y 归一化。
    linear = xyz @ XYZ_TO_LINEAR_SRGB.T
    shared_max = max(float(linear.max()), 0)
    shared_gain = 1 / shared_max if shared_max else 0
    peak_y = np.maximum(xyz[..., 1].max(axis=1), 0)
    peak_gains = np.divide(1, peak_y, out=np.zeros_like(peak_y), where=peak_y > 0)
    images = np.zeros((3, *mask.shape, 3), dtype=np.uint8)
    images_max_y = np.zeros_like(images)
    images[:, mask] = monitor_image(linear, shared_gain)
    images_max_y[:, mask] = monitor_image(linear, peak_gains[:, None, None])

    rgb_per_light = np.stack((spectrum_to_rgb(reflected_original, tables), direct_light_rgb,
                              spectrum_to_rgb(reflected_recovered, tables)))
    # 三条路径在同一组三维控制点和同一个整球网格计算，背景不参与统计。
    luminance_per_light = 683 * (rgb_per_light @ CIE_RGB_TO_XYZ[1])
    rows = reference["control_points"]
    coords = np.array([[row[f"{axis}_mm"] for axis in "xyz"] for row in rows])
    control_factors = geometry_factors(coords, scene)
    control_luminance = control_factors @ luminance_per_light.T
    control_radiance = control_factors @ np.stack(
        (reflected_original @ tables.weights, reflected_recovered @ tables.weights)).T
    points = [dict(point=row["name"], **dict(zip(("x_mm", "y_mm", "z_mm"), map(float, coords[i]))),
                   **{f"{name}_cd_m2": float(value) for name, value in zip(METHODS, control_luminance[i])},
                   image_1_w_m2_sr=float(control_radiance[i, 0]),
                   image_A_w_m2_sr=float(control_radiance[i, 1]))
              for i, row in enumerate(rows)]

    theta, phi = np.meshgrid(np.linspace(0, np.pi, 181),
                            np.linspace(0, 2 * np.pi, 360, endpoint=False), indexing="ij")
    normals = np.stack((np.sin(theta) * np.cos(phi), np.sin(theta) * np.sin(phi), np.cos(theta)), axis=-1)
    sphere_factors = geometry_factors(scene.center() + scene.radius_mm * normals, scene)
    sphere_luminance = (sphere_factors @ luminance_per_light.T).reshape(-1, 3)
    extrema = [dict(method=name, visible_min_cd_m2=float(luminance[i].min()),
                    visible_max_cd_m2=float(luminance[i].max()),
                    sphere_min_cd_m2=float(sphere_luminance[:, i].min()),
                    sphere_max_cd_m2=float(sphere_luminance[:, i].max()))
               for i, name in enumerate(METHODS)]
    pairs = [dict(left=METHODS[i], right=METHODS[j],
                  rgb_absolute=errors(rgb[i] - rgb[j]),
                  monitor_8bit=errors(images[i][mask].astype(float) - images[j][mask]),
                  luminance_cd_m2=errors(luminance[i] - luminance[j]))
             for i, j in combinations(range(len(METHODS)), 2)]
    pairs[1]["radiance_w_m2_sr"] = errors(reference["radiance"][mask] - spectral_a @ tables.weights)
    same_colors = bool(np.allclose(light_rgb, original_light_rgb, rtol=0, atol=1e-14)
                       and np.allclose(kd_rgb, original_kd_rgb, rtol=0, atol=1e-14))
    # JSON 数组和表单元组表示相同的方向，比较场景参数时统一为 JSON 形式。
    parameters = asdict(scene)
    same_scene = json.loads(json.dumps(parameters)) == json.loads(json.dumps(asdict(preset)))
    standard = source is None and same_scene and same_colors
    metadata = dict(
        case=case, title=CASES[case] if standard else "Пользовательские параметры", source=source or archive,
        mode="standard" if standard else "custom",
        source_reflectance=("JSON" if source else
                            "Lab3 archive" if case == "color_green" else "ideal white diffuser"),
        rgb_targets=dict(lights=light_rgb.tolist(), reflectance=kd_rgb.tolist()),
        parameters=parameters, wavelengths_nm=tables.wavelengths.tolist(),
        trapezoid_weights_nm=tables.weights.tolist(),
        xyz_to_cie_rgb=XYZ_TO_CIE_RGB.tolist(), cie_rgb_to_xyz=CIE_RGB_TO_XYZ.tolist(),
        smoothness=SMOOTHNESS, integral_target=1.0, shared_linear_srgb_gain=shared_gain,
        independent_peak_y_gains=peak_gains.tolist(), visible_pixel_count=int(mask.sum()),
        sphere_sampling="181 polar angles × 360 azimuths, including unlit surface",
        rgb_target_matches_reference=same_colors,
        spectral_metrics=metrics, points=points, extrema=extrema, pairs=pairs,
    )
    return dict(metadata=metadata, images=images, images_max_y=images_max_y, spectra=spectra,
                grays=display_grays(images), grays_max_y=display_grays(images_max_y))
