# JMeter 5.6.3 验收

JMeter 在线程中模拟用户，各自保存 Cookie 和 CSRF Token。HTTP Request 与断言可在测试树查看。Python 准备独立数据并核对数据库，正式运行使用 CLI。脚本首先确认 HTTP 应用连接 `city_lab2_test` 及指定 schema。

## 在 Windows 中运行

```powershell
# 从 Lab2 项目根目录运行以下命令
$jm = 'F:\InfoSystem\.tools\apache-jmeter-5.6.3\bin\jmeter.bat'
.\gradlew.bat test bootJar
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-jmeter.ps1 -JMeter $jm
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-jmeter.ps1 -JMeter $jm -Scenario 03-uniqueness -Repetitions 1
```

选择 `01-crud`、`02-conflicts`、`03-uniqueness`、`04-import` 或 `all`。默认全部、3 轮、客户端 `127.0.0.1:18092`、schema `lab1_info`。可通过 `-TargetHost localhost -Port 18102 -Schema lab2_demo` 调整。脚本复用满足条件的实例，或启动并在结束时关闭自己的单个测试进程。修改源码后先执行 `bootJar`。

每个计划独立生成账号、数据和文件。每一轮在 `jmeter/runs/l2_*/` 下保存 `summary.md`、各模块的 `results.jtl`、`database-and-http.json` 和 `html-report/index.html`。在浏览器打开最后一个文件查看 Dashboard。预期的 400、404、409 仍计入原始 HTTP 非 2xx 数，是否通过由断言、获胜方数量和数据库最终状态共同决定。连接失败、超时、500 和意外状态会使验收失败。

## GUI 演示

在 IDEA 启动 **Lab 2 - JMeter** 并保留窗口。在项目根目录执行以下命令，生成供 GUI 使用的一套测试数据和参数文件。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-jmeter.ps1 -JMeter $jm -Scenario 02-conflicts -PrepareOnly
cd .\jmeter\scenarios
& $jm -q '上一步输出的绝对路径\test.properties' -t 02-conflicts.jmx
```

从 `jmeter/scenarios` 启动时，Include Controller 通过 `../common/login.jmx` 加载公共登录。从其他目录启动 GUI 时请打开计划文件，或在启动参数中设置 `-Jincludecontroller.prefix=D:/Study-Note/InformationSystem/Lab2/jmeter/scenarios/`（按实际项目路径调整）。点击 Run 前可启用 **View Results Tree**、**Summary Report** 或 **Aggregate Report**。建议用 Tree 展示请求、响应和预期 409。三种 Listener 默认禁用以便 CLI 直接运行。GUI 模式的 `test.properties` 和 CSV 留在本地 `runs` 下，供演示使用。

| 计划 | 线程组 | 覆盖 | XML 行数 |
| --- | ---: | --- | ---: |
| 旧 `archive/city-lab2.jmx` | 13 | CRUD、同一城市竞争、名称竞争、基础导入及历史 | 2,815 |
| `01-crud.jmx` | 4 | 并发创建、编辑、删除和导入不同对象 | 487 |
| `02-conflicts.jmx` | 3 | 同一城市更新／更新、删除／删除、更新／删除 | 304 |
| `03-uniqueness.jmx` | 8 | 三种名称竞争、两种坐标创建、重复编辑及两种坐标导入竞争 | 913 |
| `04-import.jmx` | 7 | 合法、字段和嵌套对象不合法、批内重复名称或坐标、两种历史权限 | 558 |
| `common/login.jmx` | — | 匿名 CSRF、登录、会话 CSRF | 114 |

新计划合计 2,376 行、22 个线程组。重复的 13 套登录采样定义合为一个片段，四个计划各有一组 HTTP Defaults。Timer 只包围需要同步的业务请求。旧 XML 和旧实测证据保留在归档及 `docs/verification/jmeter/`。

## 隔离级别对照

停止正在运行的测试应用。在项目 PowerShell 使用当前本机数据库配置：

```powershell
$p = Get-Content config/local.properties -Raw | ConvertFrom-StringData
$env:PGPASSWORD = $p['lab2.local.db-password']
try {
    python jmeter/compare-isolation.py --jmeter $jm --psql 'C:\Program Files\PostgreSQL\17\bin\psql.exe' --db-user $p['lab2.local.db-user']
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}
```

脚本创建三份临时构建和三个独立 schema，顺序启动单实例，用相同的 02、03 计划各跑三轮。A / B 为 READ COMMITTED，B 额外提前锁定 `revision`。C 为 SERIALIZABLE。探针在实际业务事务内获取隔离级别和提交／回滚状态，C 的 SQLSTATE 40001 另计。HTML 生成在比较时关闭。

2026-12-05 实测 A 组同名并发 3/3 轮、同坐标普通创建 2/3 轮、同坐标两次导入 3/3 轮产生重复。B 组三轮全部通过。C 组没有重复记录，但三轮不同坐标并发写入中各有一个 409。具体响应、记录数和指标见 [本次复测证据](../docs/verification/jmeter/final-20261205/) 和 [俄语报告](../docs/REPORT_RU.md)。

本次全套 Dashboard 使用 [运行 l2_2bae5ffe6e](runs/l2_2bae5ffe6e/summary.md)。
