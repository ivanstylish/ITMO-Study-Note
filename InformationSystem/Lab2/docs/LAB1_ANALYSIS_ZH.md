# Lab 1 源码分析与 Lab 2 改动范围

基线为 `D:\Study-Note\InformationSystem\Lab1\Lab1`。外层 README、实验报告和答辩资料提供变体背景。相邻的 `local-variant` README 说明它是另一份源码快照，开发采用含现行配置、迁移和多语言前端的主项目。俄语报告中的题目字段声明和实际 Java 类型有差异。Lab 2 沿用实际项目类型和约束。

## Lab 1 的实现

| 项目 | 实际代码 |
| --- | --- |
| 构建和运行 | Gradle 8.5 Groovy DSL、Java 17、Spring Boot 3.3.5、嵌入式 Tomcat |
| Web 与持久化 | Spring MVC REST、Spring Security、Jackson、Jakarta Bean Validation、EclipseLink 4.0.4、JPA `EntityManager`、PostgreSQL、Flyway |
| 城市 | `City`。Long ID、Long 版本、名称非空白、自动生成 UTC 创建日期 `LocalDate`、正且有限的 float 面积、正 long 人口、boolean 首都标志、必填生活水平。建城时间 `LocalDateTime`、Long 海拔、气候、政体和州长可空 |
| 坐标与州长 | `Coordinates.x` 为非空 Long，`y` 为有限 double 且大于 −531。 `Human` 的名称非空白，int 年龄和 float 身高为正，身高有限，生日为可空 `ZonedDateTime`，由转换器保存时间点。城市与二者均为多对一关系。坐标必须存在，州长可空 |
| 接口与数据流 | 浏览器 `app.js` → JSON REST `ApiController` → `Requests` DTO 校验 → `CityService` → `ObjectRepository` → JPA `EntityManager` → PostgreSQL。读取按 ID 或分页，更新携带版本，删除以查询参数传递版本，外键保护被引用的关联对象 |
| 认证与权限 | 通过 `AuthController` 注册，`AccountService` 规范化用户名并保存 BCrypt 摘要。Spring Security 处理 `POST /login`，浏览器以会话 Cookie 认证。登录前由 `/auth/csrf` 获取 CSRF，登录后由 `/api/session` 获取当前 token。所有注册用户在 Lab 1 都拥有同一 `ROLE_USER`，已登录用户共享 CRUD 权限 |
| 事务和版本 | `PersistenceConfig` 创建 EclipseLink EMF 和 `JpaTransactionManager`。服务层 `@Transactional`，默认 `REQUIRED` 与数据库隔离级别，列表为只读。对修改/删除做版本比较，JPA `@Version` 处理数据库层版本变化。 `flush()` 提前执行 SQL，提交在事务代理退出时发生 |
| 表、索引与约束 | `city`、`coordinates`、`human`、`app_user`、`revision`，另有 Flyway 历史表。业务表主键为 identity，现有 `app_user.username` 唯一，城市名称为普通索引。 `CHECK`、`NOT NULL`、外键及 `ON DELETE RESTRICT` 保持数据约束 |
| 函数与触发器 | V1 提供自动创建日期保护和三张业务表的 revision 更新触发器。V2 定义 `average_elevation`、`group_by_area`、`names_containing`、`route_extreme_areas` 和 `route_newest_city`，V4 重绑 schema |
| 前端 | 原生 HTML/CSS/JS，`index.html` 提供首页卡片、面板导航、工具栏、表格、分页和弹窗，`ui.js` 提供通用校验和错误弹窗，`i18n.js` 支持俄中英切换。客户端轮询 `/api/revision`，按变化刷新对象数据 |
| 已有测试 | `ValidationTest` 检查边界和时间转换，`PostgresIntegrationTest` 覆盖注册登录、CSRF、CRUD、版本冲突、外键和 SQL 函数。真实数据库测试由 `integrationTest` 单独执行 |

## 最小改动

| 文件 | 用途 |
| --- | --- |
| `CityImportInput.java`、`JsonImportParser.java` | 共享导入 DTO，独立完成文件检查与 JSON 反序列化 |
| `ImportController.java` | 绑定当前认证身份，协调上传、业务事务和历史事务 |
| `CityService.java`、`ObjectRepository.java` | 复用对象创建与校验，按名称查重，在写事务开始时锁定 revision，处理批内重复 |
| `ImportHistory.java` 和 `V5__import_history.sql` | 独立事务写历史、分页查询、限制用户可见范围 |
| `AppUser.java`、`AccountService.java` | 使用持久化管理员标记。新注册用户仍为普通用户 |
| `ApiExceptionHandler.java`、`application.yml` | 上传限制、冲突状态和 Lab 2 的独立本地数据库配置 |
| `index.html`、`app.js`、`style.css`、`i18n.js` | 增加城市工具栏入口、复用弹窗和表格、历史导航以及翻译 |
| `examples/`、`jmeter/`、`src/test/` | 提供合法与非法数据、并发计划、数据库验收及回归测试 |

教师待确认项为 JSON 文件格式和城市名称按原值全局唯一。若要求 CSV 或 XML，只替换解析、文件检查、界面提示与样例。主对象创建、嵌套字段校验、历史和业务事务仍使用统一 DTO。若教师调整了名称规则，改动集中在 City 写入规则及相应查重查询、样例和测试。
