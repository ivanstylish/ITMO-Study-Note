# Information System · Lab 2 · 变体 5742

以 `D:\Study-Note\InformationSystem\Lab1\Lab1` 为基线。新增城市批量导入、导入历史与并发验收。JSON、城市名称唯一性和坐标组合唯一性均待教师确认。

- [Lab 1 源码分析与改动范围](docs/LAB1_ANALYSIS_ZH.md)
- [俄语实验报告](docs/REPORT_RU.md)
- [中俄双语答辩稿](docs/DEFENSE_ZH_RU.md)
- [JMeter 验收说明](jmeter/README.md)
- [Helios FreeBSD 部署](docs/HELIOS_ZH.md)

## 在本机的 IDEA 启动

用 IDEA 打开解压后的 `Lab2` 项目根目录（包含 `build.gradle`）作为 Gradle 项目。Project SDK 和 Gradle JVM 均选 Java 17。运行配置选择 **Lab 2 - Local**，点击 Run，等待控制台出现 `Started CityApplication`。打开 [http://127.0.0.1:8080/login](http://127.0.0.1:8080/login)。

Lab 2 需要 PostgreSQL。三个环境各自使用下列数据库和入口。

| 环境 | 应用地址 | PostgreSQL |
| --- | --- | --- |
| IDEA 日常运行 | `127.0.0.1:8080` | 本机 `city_lab2` |
| IDEA JMeter 验收 | `127.0.0.1:18092` | 本机 `city_lab2_test` |
| Helios 答辩 | 本地 `8080`、`8081` → Helios `18091` | 学校 `pg:5432/studs`，默认 schema `s407959_lab2` |

本机两个数据库使用 Lab 1 已配置的 PostgreSQL 17 和数据库账号。首次启动时 Flyway 自动建表。网页账号与数据库账号分开，访问登录页后点 **Регистрация**。城市页点 **Импорт JSON** 选择 `examples/valid.json`，在 **История импорта** 查看操作 ID、状态、用户、UTC 日期和成功数量。

如果复制项目后缺少本地配置，可从项目根目录运行一次以下命令。脚本使用 Lab 1 的连接核对并准备 Lab 2 两个数据库，生成仅在当前机器使用的 `config/local.properties`。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\prepare-local.ps1 -Lab1Config 'D:\Study-Note\InformationSystem\Lab1\Lab1\config\local.properties'
```

也可在项目根目录终端使用 `.\gradlew.bat bootRun`。如果没有看到 IDEA 的共享配置，在 **Run → Edit Configurations** 中选择现有 CityApplication，核对工作目录为项目根目录，再运行。

需要管理员演示时，在 pgAdmin 选择 `city_lab2`，授权一个已经在该库对应网页注册过的账号，再用该账号重新登录。

```sql
SELECT username, is_admin FROM lab1_info.app_user ORDER BY username;
UPDATE lab1_info.app_user SET is_admin = true WHERE username = 'your_registered_admin';
```

此角色扩展了导入历史的可见范围。原有 CRUD 接口继续要求登录，写请求使用会话 CSRF 请求头。

## 暂定 JSON 格式

- UTF-8，文件扩展名 `.json`，大小不超过 1 MB。外层数组包含 1–1000 条记录。
- 必填为 `name`、`coordinates`、`area`、`population`、`capital`、`standardOfLiving`。每条记录内 `coordinates` 包含 `x` 和 `y`。
- 州长可省略或设为 `null`。如填写 `governor`，其 `name`、`age`、`height` 必填，`birthday` 可空并使用包含偏移量的 ISO 8601 时间。
- 可选城市字段为 `establishmentDate`、`metersAboveSeaLevel`、`climate`、`government`。建城时间使用 ISO 本地时间，例如 `1980-05-06T00:00:00`。
- `Long` 字段可用十进制字符串以避免 Excel 或 JavaScript 的精度损失。服务器生成主键、版本和创建日期。
- 城市名称当前按原值精确匹配，区分大小写。创建和导入禁止重名，改名禁止使用已存在名称。历史重名记录可以编辑其他字段。
- 坐标的 `x` 和 `y` 各自可重复，组合必须唯一。正负零视为同值。多个 City 可引用同一个 Coordinates。导入为每条记录创建坐标，重复组合会使整批回滚。历史重复记录允许保留原值进行编辑。

| 样例 | 预期 |
| --- | --- |
| [valid.json](examples/valid.json) | 导入两个城市、两组坐标、一名州长 |
| [bad-fields.json](examples/bad-fields.json) | 第二条城市面积为零，整批回滚 |
| [bad-nested.json](examples/bad-nested.json) | 坐标越界和州长年龄无效 |
| [duplicate.json](examples/duplicate.json) | 批内重名，整批回滚 |
| [duplicate-coordinates.json](examples/duplicate-coordinates.json) | 两条不同名称的城市带相同坐标，整批回滚 |

历史接口 `GET /api/imports?page=0&size=10&desc=false` 默认按 ID 升序，点击 ID 表头切换。上传接口 `POST /api/imports` 接收 multipart `file` 字段，成功返回 `201` 和 `id`、`createdCount`。

## 学校要求逐项验收

| 学校要求 | 实现位置及方式 | 测试证据 | 状态 |
| --- | --- | --- | --- |
| 通过网页上传并批量创建，嵌套对象放在同一项 | `index.html`、`app.js`、`JsonImportParser.parse`、`CityImportInput` | 浏览器文件上传、`04-import` 合法请求 201 | 已实现且测试通过，JSON 格式待教师确认 |
| 任一条失败时零新增，沿用 Lab 1 领域约束 | `CityService.importCities`、`writeCity`、`writeCoordinates`、`writeHuman` | PostgreSQL 集成测试与 `04-import` 检查具体城市、坐标、州长及失败历史 | 已实现且测试通过 |
| 普通用户看自己，管理员看全部，完整的结果字段 | `ImportController.list`、`ImportHistory.list/start/finish`、`ApiController.session` | 真实会话角色，分页两种排序，`04-import` 数据库核对与两浏览器验证 | 已实现且测试通过 |
| 两项唯一性由业务层保证 | `CityService.writeCity/writeCoordinates`、`ObjectRepository.cityNameExists/coordinatesExist` | 集成测试、`03-uniqueness`、PostgreSQL 索引与触发器查询 | 已实现且测试通过，两条规则待教师确认 |
| JMeter 并发执行 CRUD 和导入 | `01-crud.jmx`、`common/login.jmx` | 32 个 HTTP 样本，合法写入均成功 | 已实现且测试通过 |
| 同一对象并发更新、删除及交叉操作 | `02-conflicts.jmx`、现有 `@Version` 与版本比较 | 24 个 HTTP 样本，获胜响应与记录最终状态一致 | 已实现且测试通过 |
| 并发创建相同唯一值并检查事务隔离 | `03-uniqueness.jmx`、`compare-isolation.py` | 每组 252 个 HTTP 样本，B 组通过；C 组出现 24 次 40001 | 已实现且测试通过，A/C 组用于对照 |
| Helios 双客户端部署演示 | `deploy-helios.ps1`、`run-helios.sh` | 本地单实例的两个独立浏览器会话验证同步；Helios 非交互 SSH 认证失败 | 已实现，远端尚未验证 |

4 项单元测试和 11 项 PostgreSQL 集成测试通过。本地浏览器创建、修改、删除、成功导入的同步观测分别为 1.67、1.88、2.08 和 1.67 秒，无未捕获 JavaScript 异常。JMeter 四模块完整运行三轮，共 468 个 HTTP 样本、零业务错误。原始 JTL、数据库结果与 A/B/C 证据保存于 [本次复测目录](docs/verification/jmeter/final-20261205/)。

## 本次修改

| 文件 | 作用 |
| --- | --- |
| `static/index.html`、`style.css`、`app.js`、`i18n.js` | 可用键盘操作的三语文件控件、角色与历史查看范围、独立历史排序 |
| `ApiController.java`、`ImportController.java`、`ImportHistory.java` | Session 角色以及先排序再分页的权限范围查询 |
| `CityService.java`、`ObjectRepository.java` | 所有坐标写入口共享组合查重，沿用公共锁、版本规则和导入事务 |
| `TestTargetController.java`、`PostgresIntegrationTest.java` | 仅测试 profile 的数据库目标检查，扩展 HTTP、权限、排序和回滚集成验收 |
| `jmeter/common/`、`jmeter/scenarios/`、`jmeter/archive/`、`run.py`、`compare-isolation.py`、`scripts/run-jmeter.ps1` | 单文件测试计划拆为四模块，公共登录、独立准备、Dashboard 和隔离对照 |
| `scripts/deploy-helios.ps1`、运行及答辩文档、导入样例 | SSH 双端口转发、明确本地与远端操作、可演示的重复坐标样例 |

原 JMX 2,815 行、13 组，重构后 2,376 行、22 组。13 套重复的登录定义合为一个公共片段。继续复用 Lab 1 CRUD、筛选、普通城市排序、特殊查询、版本校验与 revision 轮询，以及 Lab 2 的解析器和独立历史事务。V1–V5 迁移文件保留原内容。
