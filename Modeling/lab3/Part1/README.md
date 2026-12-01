# УИР3 第一部分 · Исследование свойств СМО

- [俄文报告 Word](report/3310_Чжун_Цзяцзюнь_УИР3_часть1_final.docx) · [俄文报告 PDF](report/3310_Чжун_Цзяцзюнь_УИР3_часть1_final.pdf)
- [可直接打开的 GPSS 模型](models/native/) · [代表性标准报告](results/uir1/reports/) · [所选场景复跑记录](results/uir1/replay/verification.csv)
- [Форма 1](results/uir1/tables/form1.csv) · [完整 Форма 2 与实验结果](results/uir1/tables/) · [全量原始报告与模型压缩包](results/uir1/gpss_evidence.zip)
- [本次修订](revision_summary.md) · [验收记录](verification.md) · [中俄双语答辩](defense_RU_ZH.md)

## 用 GPSS World Student 复现

1. 用 **File → Open** 打开 [uir2_r01.gps](models/native/uir2_r01.gps)。模型含参数和 `RMULT`，到达流 Т 的模型也内嵌了原始 300 个间隔。
2. 要检查参数，在编辑器顶部找 `Servers`、`BufferCap`、`MeanGap`、`MeanSvc`，分别表示设备数、等待位、平均到达间隔和平均服务时间。需要改动时先 **File → Save As** 保存副本。修改设备数时同步修改 `Slots STORAGE`。缓冲区 `-1` 表示不限容量。对于涉及拟合分量的均值改动，要同步调整对应量，建议直接选择已准备好的场景模型。默认设定保留 `#` 乘法和 **Create Standard Reports**。
3. 点 **Command → Create Simulation**。Journal 出现 **Ready** 后，点 **Command → START**。输入完整指令 `START 100000` 并点 **OK**。重复一次独立实验时，重新创建 Simulation。继续同一次实验时输入的是新增退出数。
4. 结束后打开自动出现的 **Standard Report**。**FACILITY** 每行给出一台设备的利用率。**QUEUE → WAITING → AVE.CONT.** 给出平均队长，**STORAGE → SLOTS → UTIL.** 给出总体实际利用率。**TABLE → WAITHIST / STAYHIST → MEAN / STD.DEV.** 给出已完成请求的等待和逗留时间均值、标准差。**SAVEVALUE** 中的 `ARRIVALS`、`COMPLETED`、`LOSSES` 分别是到达、完成、拒绝计数。
5. `uir2_r01` 窗口应显示 100 002 次到达、57 464 次完成、42 536 次拒绝、2 次尚在系统中。等待均值为 6.654 秒。这是第一轮复现，报告正文表 2 的 6.647875 秒是八轮均值。

| 目的 | 打开的模型 | START 指令与检查 |
| --- | --- | --- |
| УИР2 系统 1 | `uir2_r01.gps` | `START 100000`，对照报告图 2–4 |
| 到达流 Т、А、П | `flow_t_95_r01.gps`、`flow_a_95_r01.gps`、`flow_p_95_r01.gps` | 各自新建仿真，分别执行 `START 100000` |
| 过渡过程 | `tr_a_p_95_r01.gps`、`tr_b_p_90_r01.gps` | 每个模型在同一个 Simulation 里等待一条指令结束，再依次用 `START` 加 10、40、50、100、100、200、500、2000、7000、20000、70000。累计退出量由 10 增至 100 000 |
| 服务分布、设备台数 | `svc_erl2_95_r01.gps`、`svc_h2_95_r01.gps`、`k_a_1_95_r01.gps`、`k_b_3_95_r01.gps` | 各执行 `START 100000` |
| 缓冲区边界 | `buf_50_15_r05.gps`、`buf_50_16_r05.gps`、`buf_90_81_r07.gps`、`buf_90_82_r07.gps` | 各执行 `START 100000`。两对拒绝数均为 1 / 0 |
| 理论验证 | `theory_exp_75_r01.gps`、`theory_h2_75_r01.gps` | 各执行 `START 100000`，无限队列应无拒绝 |
| 手算对照 | `smoke_loss_r01.gps` | `START 4`，到达 5、完成 1、拒绝 3、在系统内 1 |

## 可选的批量整理

手动复现以上实验只需 GPSS World Student 5.2.2。Python 工具用于生成模型和参数、批量调用 GPSS、整理报告和绘图。正式输入是 УИР1 变体 115，原数据和拟合见 [输入统计](results/uir1/input_analysis.json)。参数矩阵见 [config.json](config.json)。

按组保留的 CSV 中，`Форма_2_*.csv` 使用俄文表头。压缩包中的 `runs/` 和 `reports/` 保留了完整可读源文件、原生模型、参数清单和原始报告。需要批量复算时，将它们解压到 `results/uir1/`，让路径与下列命令一致。批处理模型已包含 `START` 序列。

```powershell
python -B scripts/test_part1.py
python -B scripts/prepare.py --group uir2
python -B scripts/run_gpss.py "E:\GPSS World Student.exe" results/uir1/runs/uir2.json
python -B scripts/collect.py results/uir1/runs/uir2.json
python -B scripts/plot.py --label flow --hist-case flow_t_95
```

绘图需要 Matplotlib。重新生成 Word 可执行 `python -B scripts/build_report.py --submission`，然后用 Word 更新目录并导出 PDF。报告的正文源文件为 [report_RU_final.md](report/report_RU_final.md)。
