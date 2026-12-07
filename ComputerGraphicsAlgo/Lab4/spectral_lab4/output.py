"""导出本次计算的图像、原始数值和物理单位。"""
import csv
import json

from matplotlib.axes import Axes
from matplotlib.figure import Figure
from PIL import Image

from .experiment import METHODS
from .scene_io import output_path

FIGURE_BG = "#ffffff"
ORIGINAL = "#344960"
RECOVERED = "#007d76"
SPECTRUM_LABELS = {"Kd": "Отражение сферы"}


def draw_spectrum(ax: Axes, wavelengths, pair, name):
    original, recovered = pair
    ax.plot(wavelengths, original, color=ORIGINAL, linewidth=1.5, label="Исходный")
    ax.plot(wavelengths, recovered, color=RECOVERED, linewidth=1.5, linestyle="--",
            marker=".", markersize=3.0, label="Восстановленный")
    # 坐标轴稍超出首末采样点，避免端点的标记被绘图区裁掉。
    ax.set(title=SPECTRUM_LABELS.get(name, f"Источник {name}"),
           xlabel="Длина волны, нм",
           ylabel="Коэффициент отражения" if name == "Kd" else "Осевая сила, Вт/(ср·нм)",
           xlim=(377, 783), xticks=(380, 480, 580, 680, 780))
    ax.grid(alpha=.22)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(loc="best", fontsize=8)


def comparison_figure(images):
    figure = Figure(figsize=(10.2, 3.65), facecolor=FIGURE_BG, layout="constrained")
    for ax, image, name in zip(figure.subplots(1, 3), images, METHODS):
        if image.ndim == 2:
            ax.imshow(image, cmap="gray", vmin=0, vmax=255)
        else:
            ax.imshow(image)
        ax.set_title(name, loc="left")
        ax.set_axis_off()
    return figure


def write_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        columns = list(dict.fromkeys(key for row in rows for key in row))
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def export(result, directory):
    directory = output_path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    metadata = result["metadata"]
    wavelengths = metadata["wavelengths_nm"]
    for key, suffix in (("images", ""), ("images_max_y", "_maxY")):
        for name, image in zip(METHODS, result[key]):
            Image.fromarray(image).save(directory / f"{name}{suffix}.png")
        comparison_figure(result[key]).savefig(directory / f"comparison{suffix}.png", dpi=150)
    # 灰度复用同一次计算的两种显示映射，CSV 仍保存未归一化的物理量。
    for key, suffix in (("grays", "_gray"), ("grays_max_y", "_maxY_gray")):
        for name, image in zip(METHODS, result[key]):
            Image.fromarray(image).save(directory / f"{name}{suffix}.png")
    spectra = result["spectra"]
    columns = min(2, len(spectra) - 1)
    rows = (len(spectra) - 2) // columns + 2
    figure = Figure(figsize=(9, 3 * rows), layout="constrained")
    grid = figure.add_gridspec(rows, columns)
    for i, (name, pair) in enumerate(spectra.items()):
        ax = figure.add_subplot(grid[-1, :] if name == "Kd" else grid[i // columns, i % columns])
        draw_spectrum(ax, wavelengths, pair, name)
        original, recovered = pair
        quantity = "reflectance" if name == "Kd" else "axial_spectral_intensity_w_sr_nm"
        write_rows(directory / f"spectrum_{name}.csv",
                   [dict(wavelength_nm=int(w), quantity=quantity, original=float(a),
                         reconstructed=float(b), absolute_error=float(abs(b - a)))
                    for w, a, b in zip(wavelengths, original, recovered)])
    figure.savefig(directory / "spectra.png", dpi=175)
    write_rows(directory / "points.csv", metadata["points"])
    write_rows(directory / "extrema.csv", metadata["extrema"])
    for filename, key in (("image_metrics.csv", "pairs"), ("spectral_metrics.csv", "spectral_metrics")):
        rows = []
        for item in metadata[key]:
            flat = {}
            for name, value in item.items():
                if isinstance(value, dict):
                    flat.update({f"{name}_{metric}": number for metric, number in value.items()})
                elif isinstance(value, list):
                    flat.update({f"{name}_{channel}": number for channel, number in zip("RGB", value)})
                else:
                    flat[name] = value
            rows.append(flat)
        write_rows(directory / filename, rows)
    (directory / "results.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
