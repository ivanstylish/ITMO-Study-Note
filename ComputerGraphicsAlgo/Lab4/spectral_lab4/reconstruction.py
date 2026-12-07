"""在 Lab3 的波长网格上，用有界最小二乘反求光谱。"""
import numpy as np

from lab3_color_sphere.color_conversion import CIE_RGB_TO_XYZ, spectrum_to_rgb
from lab3_color_sphere.spectral import load_tables, normalize_spd

SMOOTHNESS = 1e-8


def bounded_fit(matrix, target, upper=np.inf):
    """用活跃集求解带二阶差分平滑项的最小二乘。"""
    count = matrix.shape[1]
    second_difference = np.diff(np.eye(count), n=2, axis=0)
    design = np.vstack((matrix, np.sqrt(SMOOTHNESS) * second_difference))
    target = np.append(target, np.zeros(len(second_difference)))
    values = np.zeros(count)
    free = np.zeros(count, dtype=bool)

    for _ in range(count ** 2):
        # 下界处负梯度允许增大值，上界处正梯度允许减小值。
        gradient = design.T @ (design @ values - target)
        violation = np.where(values == 0, -gradient, gradient)
        violation[free] = 0
        index = int(violation.argmax())
        if violation[index] <= 1e-13:
            return values
        free[index] = True

        # 保持其余波长的边界约束，沿自由解方向走到最先触及的边界。
        while np.any(free):
            rhs = target - design[:, ~free] @ values[~free]
            candidate = values.copy()
            candidate[free] = np.linalg.lstsq(design[:, free], rhs, rcond=None)[0]
            below, above = candidate < 0, candidate > upper
            if not np.any(below | above):
                values = candidate
                break
            step = np.full(count, np.inf)
            step[below] = values[below] / (values[below] - candidate[below])
            if np.any(above):
                step[above] = (upper - values[above]) / (candidate[above] - values[above])
            hit = int(step.argmin())
            bound = 0 if below[hit] else upper
            values = np.clip(values + step[hit] * (candidate - values), 0, upper)
            values[hit] = bound
            free[hit] = False

    raise RuntimeError("Решатель спектра не достиг сходимости")


def xyz_target(rgb, channel_scale=1):
    # CIE RGB 是有符号的场景坐标，只在末端显示时才做色域裁剪。
    rgb = np.asarray(rgb, dtype=float)
    if rgb.shape != (3,) or not np.all(np.isfinite(rgb)):
        raise ValueError("RGB должен содержать три конечных числа")
    return CIE_RGB_TO_XYZ @ (rgb * channel_scale)


def recover_light(rgb, tables=None):
    tables = tables or load_tables()
    span = tables.weights.sum()
    # 将未知量缩放为 x = span·S，最后一行拟合 ∫S dλ = 1，I₀ 保持独立。
    matrix = np.vstack((tables.weighted_cmf.T, tables.weights)) / span
    return bounded_fit(matrix, np.append(xyz_target(rgb), 1.0)) / span


def recover_reflectance(rgb, tables=None):
    tables = tables or load_tables()
    # Lab3 用 RGB(D65·Kd)/RGB(D65) 定义材料色，先乘回白参考，再转 XYZ。
    d65 = normalize_spd(tables.d65, tables)
    weighted_d65 = tables.weighted_cmf.T * d65
    target = xyz_target(rgb, spectrum_to_rgb(d65, tables))
    return bounded_fit(weighted_d65, target, upper=1.0)
