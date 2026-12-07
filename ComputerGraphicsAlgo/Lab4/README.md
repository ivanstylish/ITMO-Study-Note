# 实验四 · 从场景 RGB 重建光谱

程序将 Lab3 线性 CIE RGB 1931 场景转换为 41 波段光源光谱和球体反射系数，使用 Lab3 的几何模型生成三路对照。俄语 Word 报告见 [Отчёт_ЛР4.docx](Отчёт_ЛР4.docx)。

## 运行

Windows 可以双击 [start_lab4.cmd](start_lab4.cmd)，启动器优先使用 Lab4 的 `.venv`。保留同级的 `Lab3` 目录及其源代码、CSV 和已保存场景。命令行在 `Lab4` 目录运行：

```powershell
python -m pip install -r requirements.txt
python -m spectral_lab4
python -m spectral_lab4 --no-gui
python test_spectral_lab4.py
python test_spectral_lab4.py --gui
```

本机可以把上述 `python` 替换为 `.\.venv\Scripts\python.exe`。GUI 使用 Tkinter，命令行无需打开窗口。可用 `--no-gui --case color_green --output ./my_results` 重算单个场景。

PyCharm 可以选择 **Lab4** 运行配置，也可以直接运行 `spectral_lab4/__main__.py`。直接运行时使用 Lab4 的 `.venv/Scripts/python.exe`。两种启动方式都会从同级目录定位 Lab3，无需把 Lab3 加为项目源根。

Lab3 项目源根仅用于 PyCharm 的静态解析和跳转。本机 Lab4 虚拟环境已在 `Lib/site-packages/lab4_lab3.pth` 添加相对路径 `../../../../Lab3`。将 PyCharm 项目解释器设为此虚拟环境后，IDE 可以通过解释器获取这条路径。重建虚拟环境后，可按需恢复这个本地配置。

## 数据关联

| Lab4 场景 | Lab3 归档 | 球体 |
| --- | --- | --- |
| `white_white` 白光白球 | [白光归档](../Lab3/lab3_color_sphere/results/white/results.json) | 按任务设定理想白色漫反射体 |
| `color_white` 彩光白球 | [彩光归档](../Lab3/lab3_color_sphere/results/colored/results.json) | 同一理想白色漫反射体 |
| `color_green` 彩光绿球 | [彩光归档](../Lab3/lab3_color_sphere/results/colored/results.json) | 原归档绿色反射谱 |

两份 Lab3 归档的球体均为绿色。前两组只替换材料光谱，再调用 Lab3 原算法补算 `image_1`、`image_2`。第三组使用原归档光谱场景。三组共享归档的相机、球体几何、屏幕、两灯位置、轴向、强度、600×600 分辨率和 `reference_diagram` 照明模型（图示约定含两次接收余弦）。所有新结果存放在 Lab4。

Lab3 截图中的 2000×2000 mm 屏幕、观察者 Z = −2500 mm、+Z 观察方向以及负 Z 光源，与 Lab3 GUI 的 `SphereApp.below()` 相符。默认对照来自两份归档的 `parameters`，对应 1200×1200 mm 屏幕、观察者 Z = 2500 mm 和 −Z 观察方向。

- `load_case` 读取归档的 `parameters`。光源形状和绿色反射系数来自归档输入，可与 Lab3 的 `data/light_spectra.csv`、`data/reflectance.csv` 核对。
- Lab3 的 `color_conversion.scene_rgb` 将单位积分的光源谱转换为 CIE RGB，并给出 `Kd_RGB = RGB(D65 · Kd) / RGB(D65)`。计算保留有符号的线性 RGB；I₀ 保持独立。PNG 和 sRGB 只用于显示。
- `spectral_lab4/reconstruction.py` 使用 Lab3 的 CIE 1931 表、RGB/XYZ 矩阵和梯形积分权重。求解在波长域拟合目标 XYZ 和二阶差分平滑项，光源加一行拟合已知的单位积分，反射谱用 D65 加权并约束在 [0,1]。白球的基准 Kd=1 表示照射谱的形状保持不变，D65 用于测色。白球重建也经过反演。
- `spectral_lab4/experiment.py` 调用 Lab3 的 `calculate`、`geometry_factors` 和三点坐标。按相同几何逐波段生成 `image_A`，一次应用 I₀。GUI 编辑颜色时，`image_2` 和 `image_A` 使用当前 RGB，`image_1` 保留参考光谱。修改几何、投影和光照参数会共同应用于三条路径。RGB 回算最大残差或光源积分相对误差超过 `1e-4` 时，程序在渲染前显示对象和残差。

## 参数编辑和复现实验

左侧的 **Параметры сцены** 可滚动，右侧提供六个结果页。屏幕宽高、整数分辨率、球心、半径、观察者与投影、光源位置与方向、I₀，以及光源和反射 CIE RGB 都可编辑。选中左侧光源表的某一行可编辑该灯。校验沿用 Lab3 的学校范围、非零方向、球体完整可见和平方像素检查。编辑 Wres 或 Hres 时，另一轴若存在合法的匹配整数分辨率就更新，并在状态栏显示联动值。无法匹配时，计算会报出参数问题。

**Загрузить данные ЛР3** 恢复选定的标准预设并计算。**Сбросить параметры** 回到最近加载的参数。可以从 Lab3 的 `results.json` 或本程序保存的 JSON 加载场景。Lab4 JSON 的 `parameters` 保存原始谱和物理场景，`rgb_targets` 保存当前颜色，便于区分独立光谱参考和自定义目标。改参后需要点击 **Восстановить и рассчитать**，成功后才能保存对应结果。

## 输出

默认在 [reconstruction_results](reconstruction_results) 下为三组场景各生成一个目录。

- `spectrum_L1.csv`、`spectrum_L2.csv`、`spectrum_Kd.csv` 包含全部 41 个波长、原始值、重建值和绝对误差。对应图见 `spectra.png`。光源比较为 W/(sr·nm)，反射系数无量纲。
- `spectral_metrics.csv` 给出输入与回算 CIE RGB、谱误差、轴向光谱积分及功率误差。I=Σw·Iλ 的单位是 W/sr。在 Lab3 的朗伯半空间发射模型下，角度积分给出 P=πI，单位 W。绝对谱参与计算和积分，求解之后没有再作归一化。
- `image_1.png`、`image_2.png`、`image_A.png` 和 `comparison.png` 共用同一线性 sRGB 曝光，再裁剪色域并按 sRGB 编码。`*_maxY.png` 按各图的最大绝对 Y 取显示倍率，对应学校的最大亮度归一化要求。
- `*_gray.png` 和 `*_maxY_gray.png` 复用 Lab3 的显示灰度转换，对应同一批彩色结果。
- `points.csv` 比较相同 P1～P3 位置的绝对亮度（cd/m²），并给出光谱路径的辐亮度（W/(m²·sr)）。`extrema.csv` 包含可见像素和整球 181×360 采样网格的极值。统计排除背景，包含未受光照的球面。
- `image_metrics.csv` 比较三个方法对的绝对 CIE RGB、绝对亮度及共同曝光的 8 位图差异。`results.json` 记录场景来源、参数、转换矩阵、积分权重和全部统计。

## 演示

1. 选择 **Белый свет и белая сфера**，在左侧展示 Lab3 数据来源、观察参数和光源表。
2. 在 **Спектры источников** 切换 L1/L2，展示回算 RGB 及强度、功率积分。在 **Спектр отражения** 查看 Kd；在 **Погрешности и таблицы** 滚动到 780 nm。
3. 在 **Цветные изображения** 和 **Тона серого** 分别切换共同曝光与最大 Y 映射。在 **Абсолютная яркость** 对照三点和极值。
4. 选择 **Цветной свет и цветная сфера**，比较绿球的反射谱及三种渲染结果。修改灯的 I₀，点击 **Восстановить и рассчитать**，再保存 JSON 或结果。

`overleaf/` 和旧版答辩笔记保留原实验内容。新版以本 README、俄语 Word 报告和本次程序导出的结果为准。
