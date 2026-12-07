"""定位相邻的 Lab3 源码和场景归档。"""
from pathlib import Path
import sys

LAB3 = Path(__file__).resolve().parents[2] / "Lab3"
# 运行时直接复用相邻项目的 Lab3 源码，启动无需 IDE 设置或环境变量。
if str(LAB3) not in sys.path:
    sys.path.insert(0, str(LAB3))
