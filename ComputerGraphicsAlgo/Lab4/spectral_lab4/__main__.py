"""模块入口，启动 Tk 界面或重算并导出标准实验。"""
import argparse
from pathlib import Path
import sys

# PyCharm 的 Current File 会直接执行本文件，此时从上一级目录导入完整包。
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from spectral_lab4.experiment import CASES, run


def main():
    parser = argparse.ArgumentParser(description="ЛР 4. Построение спектра по цвету")
    parser.add_argument("--no-gui", action="store_true", help="выполнить расчёт и экспорт без окна")
    parser.add_argument("--case", choices=["all", *CASES], default="all")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "reconstruction_results")
    args = parser.parse_args()
    if not args.no_gui:
        from spectral_lab4.gui import launch

        launch()
        return

    from spectral_lab4.output import export

    # 每组实验使用独立输出目录，命令行和 GUI 调用同一个计算入口。
    cases = CASES if args.case == "all" else (args.case,)
    for case in cases:
        destination = args.output / case
        export(run(case), destination)
        print(f"{CASES[case]} → {destination}")


if __name__ == "__main__":
    main()
