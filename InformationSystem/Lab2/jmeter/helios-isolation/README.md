# Lab 2 在 Helios 上对照事务隔离级别

在已安装 JMeter 的 Helios 上解压，然后从解压目录运行。脚本先跑 A 的 `READ COMMITTED`，再跑 C 的 `SERIALIZABLE`，每组运行一次 `03-uniqueness`。两组都关闭提前写锁，应用会在业务事务内记录实际隔离级别。

```sh
tar -xzf Lab2_5742_Helios_Isolation.tar.gz
cd helios-isolation
sh run-isolation.sh
```

无参数模式需要 Helios 安装 PostgreSQL 服务端工具。每组会创建自己的临时 PostgreSQL。使用已经初始化的学校 Lab 2 schema 时，改用以下命令。此模式会向 schema 写入并保留本轮测试数据，A 组可能留下重复的测试城市或坐标。

```sh
sh run-isolation.sh --school-schema s407959 --reuse-school-schema
```

如果老师要求分开运行，在相同参数后分别追加 `--group A` 和 `--group C`。使用 `--port 18192` 可以改测试应用端口，使用 `--jmeter` 可以指定 JMeter 可执行文件。

每次运行结束后查看终端输出的 `comparison.md` 路径。表中的 `JMeter Err` 统计 JTL 中被标记失败的样本，`HTTP 4xx/5xx` 统计响应状态码，`Verification errors` 包括响应组合和数据库验收报告。如果出现非零验收错误，查看相应组的 `database-and-http.json` 和应用日志。对照脚本在两组都生成报告且记录了预期的实际隔离级别后视为完成。
