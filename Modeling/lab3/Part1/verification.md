# УИР3 第一部分 · 验收记录

验收日期 2026-11-29。使用 Windows 上的 **GPSS World Student 5.2.2** 运行 835 次独立复制或基础试验，生成 **3,155 份原生 `.gpr` 报告**及对应的文本。主输入采用用户确认的 УИР1 和 УИР2 成果。

| 验收项 | 状态 | 可核验证据 |
| --- | --- | --- |
| 学校任务、理论教材和 Lecture 3 | 已完成并验证 | 核读相关内容并渲染检查原始 Форма 1/2。文件路径与用途见 [实验计划](experiment_plan.md) |
| УИР1 原样本及拟合 | 已完成并验证 | 300 项与工作簿 `101-150` 页第 16 列逐项相等。采用原 H₂，保留两样本 KS 未通过的结论。见 [主数据](results/uir1/input_analysis.json) |
| 学校短序列 | 历史预实验归档 | 学校原始序列保留在 lab3 根目录，预处理诊断在 [原始证据包](results/uir1/gpss_evidence.zip) 内的 `history/preview/` |
| GPSS 翻译、基本逻辑和终止 | 已完成并验证 | 手算案例 t=5 到达 5、完成 1、丢失 3、在途 1、w=0、u=2.4，和 [原始 GPR](results/uir1/reports/smoke_loss_r01/n4.gpr) 一致。Т、А 两个小例也通过报告检查 |
| 2.2.1 复现 УИР2 | 已完成并验证 | 8 份报告。9 个可对应指标最大相对误差 0.296%。见 [误差表](results/uir1/tables/comparison_uir2.csv) |
| 2.2.2 过渡过程与仿真规模 | 已完成并验证 | 29 个条件 × 8 次复制 × 11 个检查点，2,552 份报告。全部达到判据。过渡长度上界介于 300–10,000，后续统一为每次 N=100,000。见 [判稳结果](results/uir1/tables/stability_transition.csv) |
| 2.2.3 三种到达流 | 已完成并验证 | 12 个条件，96 份报告。ρ=0.95 时 Т/А/П 丢失率分别为 25.16%/25.01%/14.88%。见 [Форма 2](results/uir1/tables/Форма_2_flow.csv) |
| 2.2.4 三类服务时间分布 | 已完成并验证 | 12 个条件，96 份报告。Exp、Erlang-2、H₂ 的服务样本 CV 接近 1、0.7071、2。见 [完整指标](results/uir1/tables/form2_service.csv) |
| 2.2.5 缓冲区容量 | 已完成并验证 | 20 个条件，160 份报告。ρ=0.5/0.9 时 E=16/82 无观测丢失，各减少一个等待位会丢失 1 项。见 [边界](results/uir1/tables/buffer_buffer.csv) 和 [Форма 2](results/uir1/tables/Форма_2_buffer.csv) |
| 2.2.6 设备台数 | 已完成并验证 | 两套约束共 24 个条件，192 份报告。固定外部负载和固定每台 ρ 下的绝对与归一化时间均已给出。见 [完整指标](results/uir1/tables/form2_servers.csv) |
| §3.4 M/M/1 和 M/G/1 | 已完成并验证 | 6 个条件，48 份报告。无限队列无丢失，理论等待/逗留相对误差最大 3.0824%。见 [理论比较](results/uir1/tables/comparison_theory.csv) |
| §3.5 等待、逗留分布 | 已完成并验证 | ρ=0.95 的 Т 场景 `P(W=0)=0.3944`。等待和逗留的 CV 为 1.3044、0.8023。比较经验分箱与指数参照，并用 M/M/1 理论分布校验。见 [Т 拟合诊断](results/uir1/tables/distribution_fit_flow_t_95.csv) 和 [M/M/1 对照](results/uir1/tables/distribution_fit_theory_exp_75.csv) |
| 两个学校表格与图 | 已完成并验证 | [Форма 1](results/uir1/tables/form1.csv) 列出 107 个配置。各组俄语 Форма 2 来自 GPSS REPORT。图从输入样本或对应输出表生成 |
| 报告与答辩材料 | 已完成并验证 | [俄语报告 Word](report/3310_Чжун_Цзяцзюнь_УИР3_часть1_final.docx)、[俄语报告 PDF](report/3310_Чжун_Цзяцзюнь_УИР3_часть1_final.pdf)、[中俄理论](theory_RU_ZH.md)、[双语答辩](defense_RU_ZH.md) |
| 工作范围 | 已完成并验证 | 修改集中在 `lab3/Part1`。保留学校原文件与 УИР1/УИР2 成果。本项目仅覆盖第一部分 СМО |

## 运行与检查方法

- 引擎版本 5.2.2.0，`GPSS World Student.exe` 的 SHA-256 为 `caaa232b24ef895b8590b2bb7cbe07813635d4b2bdb59dafdfa2af91a9b7efbb`。本地使用核对过的学生版 MSI 解包运行。批量启动脚本调用的是该程序的 **Create Simulation**，不是 Python 事件仿真。
- 翻译并执行小例时，按实际引擎调整了数字字面量精度、`STORAGE` 与 `TABLE` 的数值操作数及 PLUS 条件写法。`numbers.txt` 保留全精度。输入 GPSS 字面量时取 14 位有效数字，与原始序列逐项核对到相对误差 `10⁻¹³`。
- `collect.py` 核对模型与运行指纹、`N=完成+丢失`、`到达=N+在途`、设备和队列占用范围，以及等待/逗留/服务直方图样本数。终止时在途数取 STORAGE 已占名额加 `DELAY`，避免 `LEAVE` 唤醒与 `DEPART` 之间重复计数。
- 4 项 Python 工具测试通过，覆盖数据、参数、累计 START 序列、独立马尔可夫基准和报告解析。此前 3,155 份 `.gpr` 全部逐份提取并与文本比对。本次全量模型、参数和报告装入 [证据包](results/uir1/gpss_evidence.zip)，归档前逐项核对字节。直接可打开的代表性报告保留在 results/uir1/reports。
- 在本机已安装的 GPSS World Student 5.2.2 重跑 17 个场景，37 个检查点的计数、统计和直方图频数与原结果一致。另从编辑器打开 `uir2_r01.gps` 并手动执行 `START 100000`，统计与批量运行一致。见 [本次复跑数据](results/uir1/replay/verification.csv) 和 [界面执行所得标准报告](results/uir1/replay/uir2_r01_manual.txt)。
- Word 导出的最终 PDF 共 25 页，已逐页检查封面、页码、公式、图表与续表。逐项核对 21 条目录链接的目标页。报告包含 18 张表、13 幅图，其中 3 幅为真实 GPSS 窗口。八份完整俄文 Форма 2 共 397 行。

结论的适用范围包括有限实验长度、给定的随机数生成器初值、给定缓冲结构，以及 Т 的固定顺序循环。过渡长度为上述判据下的上界估计，零观测损失来自已运行的轨迹。
