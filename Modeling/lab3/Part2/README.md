# УИР3 第二部分 · A38 / B10

[合并报告 Word](../3310_Чжун_Цзяцзюнь_УИР3.docx) · [合并报告 PDF](../3310_Чжун_Цзяцзюнь_УИР3.pdf) · [验证记录](verification.md)

变体为 M3。设备数 K = (1, 1, 2, 2)，平均服务时间 b = (10, 12, 15.5, 25) 秒。节点 1 到边界 0、节点 2、3、4 的概率依次为 0.2、0.5、0.1、0.2。节点 2、3、4 服务后返回节点 1。基准瓶颈在节点 1，服务分布实验修改节点 2。

## 用 GPSS World Student 5.2.2 复现

1. 用 **File → Open** 打开 [封闭网络](models/closed_network.gps) 或 [开放网络](models/open_network.gps)。封闭模型默认 M = 7，开放模型默认 λ = 0.018 请求/秒，两者均为指数服务。
2. 选择 **Command → Create Simulation**。在 **Command → START** 对话框输入完整指令 `START 1,NP`。Journal 中显示 `Clock is 160000.000000` 后，选择 **Command → RESET**，再在 **Command → START** 中输入 `START 1`。最终报告时间区间为 160 000–2 560 000 秒。
3. 在 **Standard Report → QUEUE** 查看 `WHOLE` 的 `AVE.CONT.`（平均在网数）及 `LINEONE` 至 `LINEFOUR` 的平均队长。在 **STORAGE** 看四个资源池的 `UTIL.`。在 **TABLE** 看 `WNETWORK`、`TNETWORK` 的均值、标准差及频数。在 **BLOCKS** 看 `CYCLEEND` 附近 `DEPART` 的 `ENTRY COUNT`，将其除以统计窗口秒数得到网络吞吐率。
4. 封闭模型首轮应显示 47 021 次完整循环、平均在网 7、节点 1 利用率 0.982、网络平均逗留 357.267 秒。开放模型首轮应显示 43 052 次退出、平均在网 11.532、网络平均逗留 642.846 秒。合并报告表中的数值是四轮均值。[封闭手动报告](results/manual/closed_network_manual_report.txt) · [开放手动报告](results/manual/open_network_manual_report.txt)

### 调整实验条件

| 要复现的条件 | 在模型副本中改动 |
| --- | --- |
| 闭网请求数 | 改 `Population EQU`，例如 1、6、7 或 16 |
| 开网输入强度 | 改 `MeanGap EQU` 为 1/λ，并同步修改记录用的 `ArrivalRate EQU`。例如 λ = 0.019 对应 52.631578947368 秒 |
| 节点 2 服务分布 | `ServiceMode EQU` 取 1、2、3，依次为指数、Erlang-2、H₂，三个分布均值均为 12 秒 |
| 到达流 | 开放模型的 `ArrivalMode EQU` 取 1 为泊松，取 2 为等间隔 |
| 缩短瓶颈服务 | 在封闭模型原副本中改 `MeanOne EQU 5`，保持 `PoolOne STORAGE 1` |
| 增加瓶颈设备 | 从原封闭模型另存副本，改 `PoolOne STORAGE 2`，保持 `MeanOne EQU 10` |

修改后重新 **Create Simulation** 再执行三步。长窗口、等吞吐率和各轮初值以 [参数清单](results/runs/) 为准。批量目录里的 `native/*.gps` 已含 START、RESET 与自动导出命令。现场展示优先打开上面的两个手动模型，可停留在报告窗口。

## 结果及可选批量复现

- [实验汇总](results/summary.csv) · [每轮统计](results/replications.csv) · [临界判定](results/critical.json) · [直方图频数](results/histogram_bins.csv)
- [Форма 1](results/Форма_1.csv) · [Форма 2](results/Форма_2.csv) · [Форма 3](results/Форма_3.csv)
- [原始标准报告目录](results/reports/) 每个案例分别含 GPSS 原生 `.gpr` 和文本。代表性结果包括 [M=7](results/reports/c_m07_r01/n1.gpr)、[缩短服务](results/reports/b_fast_r01/n1.gpr)、[增加设备](results/reports/b_two_r01/n1.gpr)、[开放基准](results/reports/o_l18_r01/n1.gpr)、[Erlang-2](results/reports/c_erl07_r01/n1.gpr) 和 [确定性输入与 H₂](results/reports/det_hyp19_long_r01/n1.gpr)。

Python 用于准备参数和原生模型、调用已安装 GPSS、读取报告、计算解析基准及作图。手动步骤只需 GPSS。在项目根目录用以下命令重新汇总结果。

```powershell
python -B lab3/Part2/scripts/collect_network.py
python -B lab3/Part2/scripts/report_data.py
python -B lab3/Part2/scripts/figures.py
```

需要重新生成实验时，依次用 `experiment.py` 准备 `closed`、`closed_followup`、`open`、`open_extended`。每个阶段用 `lab3/Part1/scripts/run_gpss.py` 调用本机 GPSS，传入程序路径和相应的 `results/runs/<阶段>.json`，然后用 `collect_network.py --stages` 汇总已完成阶段。闭网汇总为后续实验提供 M* 和匹配用的 λ。最长场景允许较长的运行超时，例如 `--timeout 150`。作图需 Matplotlib，生成 Word 需 python-docx。运行 `build_combined.py` 后，用 Word 更新目录并导出 PDF。
