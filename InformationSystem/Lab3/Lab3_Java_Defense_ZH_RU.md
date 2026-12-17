# Lab 3 Java 源码答辩题｜Вопросы по реализации

按老师上次让你指出提交位置的问法排序。题目是预测。行号对应 F:/InfoSystem/Lab3 当前源码，Java 路径从 src/main/java/edu/lab/city 开始。IDEA 用双击 Shift 搜类名，再用 Ctrl+G 跳行。先练 1–8、11–14、18、23、27、31。

## 一、先在白板上画出提交边界

```text
POST /api/imports → ImportController.upload → ImportCoordinator.execute
T1  start → 提交 IN_PROGRESS 和恢复时间
    input.get → 取 multipart 并解析 JSON
T2  prepare → 提交 object_key、原名、长度等，状态仍为 IN_PROGRESS
T3  lockPrepared → MinIO PUT → importCities → [可注入异常]
    → MinIO STAT → succeed → 回调返回 → Spring 提交 PostgreSQL → 返回 Receipt
异常路径（T1 之后）→ 新事务重新查历史并尝试补偿 → 必要时定时重试
```

### 1. Где именно выполняется commit? 具体在哪一行提交？

**现场打开** config/PersistenceConfig.java:44–47 和 service/ImportCoordinator.java:44–68。指着 65 行说“回调返回”，66 行说“模板完成事务”，67 行只是日志。业务源码没有手写 connection.commit()。

**口答** Я использую TransactionTemplate. После нормального возврата из callback Spring вызывает commit у JpaTransactionManager. К моменту возврата из execute основная транзакция уже зафиксирована.

第 64 行 succeed 只是 UPDATE。若老师要进框架，Ctrl+B 进 TransactionTemplate.execute，找 transactionManager.commit(status)，再看 JpaTransactionManager.doCommit。第 51、56 行也各有一次独立的事务边界。

### 2. Сколько транзакций приходится на один импорт? 为什么不全放进一个事务？

**口答** На успешном пути три локальные транзакции. Первые две сохраняют сведения для восстановления. Третья атомарно фиксирует данные и статус успеха.

service/ImportHistory.java:29–54。T1 保留解析失败记录，T2 让进程在 PUT 后崩溃时仍有持久化的键可查。若一起回滚，恢复任务可能找不到待删文件。失败路径还可能启动补偿事务。T1 在 try 外，连历史都没创建成功时尚未上传。

### 3. Почему importCities не делает отдельный commit? 有注解为什么没单独提交？

**口答** У шаблона задан REQUIRES_NEW, а у importCities по умолчанию REQUIRED. Метод присоединяется к уже открытой транзакции.

service/CityService.java:154–180。模板每次执行新开事务，已有外层事务时将其挂起。跨 Bean 调用 cities.importCities 加入 T3。若这里改成 REQUIRES_NEW，城市可能先提交，之后 verify 失败也撤不回。类内部直接调用其他方法也不会再次经过 Spring 代理。

### 4. Чем flush отличается от commit? SQL 已发出为什么还能回滚？

**口答** Flush синхронизирует контекст персистентности с БД внутри текущей транзакции. До commit изменения ещё можно откатить.

导入新增走 service/CityService.java:90 的 repository.insert，再看 repository/ObjectRepository.java:54–56 的 persist + em.flush()。第 91 行是已有城市的更新分支。用第 62 行故障证明 SQL 可以执行后再回滚。不要说所有 SQL 都等到 flush 才发出。序列号有空缺也不能证明有残留行。

### 5. Почему JDBC и JPA откатываются вместе? 怎么证明历史和实体同事务？

**口答** JdbcTemplate и JPA используют один DataSource. JpaTransactionManager предоставляет JDBC-коду соединение текущей транзакции через Spring.

config/PersistenceConfig.java:22–26、44–47，service/ImportHistory.java:23–26、51–54。Hibernate 写实体，JdbcTemplate 改历史。关键是同一数据源、Spring 管理的连接及同一事务上下文。自己另开独立连接就不能如此推断。现场还可指出成功标记与城市在同一回调内。

### 6. Где происходит rollback? catch 会不会吞掉异常？

**口答** Исключение выходит из callback. Сначала шаблон обрабатывает откат, затем внешний catch запускает компенсацию.

service/ImportCoordinator.java:57–78。业务 RuntimeException 在模板外捕获，故障注入最后转 500，其余重新抛出。若异常发生在 commit 通信阶段，结果可能未知，不能直接断定回滚。Spring 声明式事务默认对 RuntimeException 和 Error 回滚，受检异常需看 rollbackFor 等配置。

### 7. Это настоящий двухфазный commit? 两阶段在哪里？

**口答** Это прикладный протокол с подготовкой, локальной фиксацией и компенсацией. MinIO не участвует в XA. Решение о публикации файла определяется зафиксированным статусом в PostgreSQL.

准备阶段先登记键、上传对象，确认阶段写入业务数据、核验对象、提交成功状态。PUT 在数据库提交前已经生效。没有两个 XAResource 投票、没有 MinIO prepare/commit，也没有临时键重命名。失败靠删除和恢复实现最终清理。通过应用下载的可见性由数据库控制，直接访问存储的观察者可能看到待决对象。

### 8. Что если COMMIT прошёл, но ответ потерялся? 为什么 catch 不能直接删文件？

**口答** Ошибка связи не доказывает откат. Я повторно проверяю состояние под блокировкой. Если в БД уже SUCCEEDED, файл сохраняется.

service/ImportHistory.java:51–54、66–71。成功清空 next_cleanup_at，清理又排除 SUCCEEDED，立即补偿还要求 IN_PROGRESS。数据库不可用时暂缓判断。历史实测有 HTTP 503 但业务对象和文件都成功的例子。客户端应先查历史，随机 UUID 不能保证重复请求只执行一次。

## 二、故障演示与重启恢复

### 9. Зачем нужен Supplier<Upload>? 为什么晚一点才解析？

**口答** Я откладываю чтение файла до создания записи в журнале, чтобы зафиксировать и ошибки разбора.

web/ImportController.java:49–56，service/ImportCoordinator.java:51–56，application.yml 的 resolve-lazily。Lambda 由 input.get() 同步调用，解析时没有占着 T3。进入该流程前已被权限或容器拒绝的请求不保证有历史。

### 10. Что именно проверяется до загрузки и после неё? 哪些错误会触发删文件？

**口答** Структура JSON проверяется до PUT, а бизнес-ограничения проверяются при записи объектов.

web/JsonImportParser.java:19–43 检查非空、.json、1 MiB、1–1000 条，拒绝重复字段、尾随内容和浮点转整数。service/CityService.java:158–190 再做 Bean Validation、版本和重复检查。解析失败没有键，直接记 FAILED。业务失败可能已经 PUT，必须补偿。文件大小与整个 multipart 请求上限 2 MB 是两项配置。

### 11. Что произойдёт при отказе MinIO? 上传成功后存储才挂呢？

**口答** Ошибка PUT или STAT прерывает транзакцию. Если удалить объект сразу нельзя, остаётся задача восстановления.

service/ImportFileStorage.java:59–77、89–101。PUT 失败时还没插城市，STAT 失败时可能已 flush，两种情况都不能提交 T3。首次删除失败通常记 RECOVERY_REQUIRED。恢复后删除并转 FAILED。若存储在最后一次 STAT 之后才失效，代码无法保证持续可下载。

### 12. В какой момент вы отключили PostgreSQL? 为什么要测两个时间点？

**口答** До начала импорта файл ещё не отправлен. После PUT ключ уже сохранён в журнале, поэтому после восстановления БД можно удалить оставшийся объект, если импорт не был зафиксирован.

请求前停库检验无副作用。PUT 后、提交前停库才能展示孤儿对象恢复。数据库离线时无法写入新的失败状态，先展示待决键，恢复后再核对历史、三类对象和键。提交确认丢失另见第 8 题。

### 13. Покажите RuntimeException между обращениями к разным ресурсам. 异常插在哪里？

**口答** Я выбрасываю DefenseFailure после записи объектов и flush, но до запроса statObject к MinIO и до commit.

web/ImportController.java:43–48 要求 defense profile、管理员和请求头 `X-Lab3-Fault: after-flush`。service/ImportCoordinator.java:60–64、73–76、123。使用全新有效数据，避免先触发 400/409。预期 500，检查 City、Coordinates、Human 全部无新增，历史失败，键清理。只展示 500 不足以证明回滚。

### 14. Что если приложение завершится до catch? 谁还会删文件？

**口答** После перезапуска планировщик читает просроченные записи из БД. Ему не нужна память предыдущего процесса.

CityApplication.java:8，service/ImportCoordinator.java:81–114，service/ImportHistory.java:60–76。默认首次延迟 15 秒，此后每轮结束再等 15 秒，每批最多 16 条。准备租期 90 秒，清理失败约 30 秒后可重试。到期表示可以扫描，不保证精确执行时间。

### 15. Почему FAILED снова попадает в очистку? 删除一次还不够？

**口答** PUT может завершиться на сервере уже после тайм-аута клиента. Поэтому ключ повторно проверяется и удаляется.

service/ImportCoordinator.java:95–109。无键失败不再调度。有键删除成功后默认 3600 秒再清理，当前代码没有最大次数，历史积累会增加负担。service/ImportFileStorage.java:89–97 将 NoSuchKey、NoSuchBucket 视为已不存在。

### 16. Что означает prepare? Есть ли статус PREPARED?

**口答** Подготовленность выражена сочетанием IN_PROGRESS и непустого object_key.

service/ImportHistory.java:35–49。prepare 更新元数据并续期，requirePending 要求恰好一行。资源文件 db/migration/V6__stored_import_files.sql 约束 UUID、键唯一性、文件字段、状态与计数，并对待清理时间建部分索引。没有 PREPARED 枚举状态。
## 三、文件访问、并发与 JMeter

### 17. Как скачать исходный файл? Можно ли скачать чужой?

**口答** Сервер сначала проверяет владельца и статус операции, затем читает исходный объект по ключу из БД.

web/ImportController.java:66–74，service/ImportHistory.java:79–89。GET /api/imports/{id}/file 只允许 SUCCEEDED 且有键的记录，普通用户还按用户名过滤，管理员可跨用户。无权或无文件返回 404。返回附件使用清理后的原名，下载的是原始字节。service/ImportFileStorage.java:69–83 校验长度，不能发现等长篡改。SHA-256 对比来自测试。

### 18. Как вы предотвращаете гонку между импортом и очисткой? 90 秒到了会误删吗？

**口答** Импорт удерживает блокировку строки журнала до конца транзакции. Очистка использует FOR UPDATE SKIP LOCKED и пропускает занятую строку.

service/ImportHistory.java:45–49、66–71。扫描只选候选 id，实际删除前重新检查并加锁。即使上传超过租期，T3 持锁时也会被跳过。若清理先完成，lockPrepared 匹配不到行，导入在 PUT 前终止。

### 19. Два пользователя одновременно создают один город. Почему не появятся дубликаты?

**口答** Перед проверкой уникальности обе транзакции блокируют одну строку revision. Вторая ждёт, а затем при READ_COMMITTED видит результат первой.

repository/ObjectRepository.java:25–45，service/CityService.java:76–77、108–109、156–173。锁的是 revision 表 id=1，不是尚不存在的城市。首个提交后另一个再查重，冲突返回 409，首个回滚则后者可能成功。HashSet 只负责单文件内城市名。依赖所有相关写路径遵守同一锁协议。

### 20. Чем отличаются три механизма блокировки? 为什么还要 @Version？

**口答** Блокировка журнала защищает файл, блокировка revision сериализует запись, а версия помогает обнаружить устаревшие изменения.

domain/Coordinates.java:20、domain/City.java:17、domain/Human.java:16，service/CityService.java:139–151。两个用户先后保存旧表单，即使写入排队，第二份表单仍可能过时。版本用来识别这种情况。导入新实体时服务端分配版本。

### 21. Что будет при одинаковых именах файлов? А при повторной отправке?

**口答** Имя файла используется для скачивания. Ключ строится из UUID конкретной операции, поэтому одинаковые имена не приводят к перезаписи.

service/ImportCoordinator.java:50–55、117–120。相同文件名、不同合法数据可以都成功。相同内容重传会重新生成 UUID，可能因业务重复返回 409。没有客户端幂等键。

### 22. Запросы действительно выполняются параллельно? Где узкое место?

**口答** Разбор и загрузка разных файлов могут идти параллельно. Запись в реестр сериализована, а сетевые операции внутри транзакции удерживают соединение.

service/ImportCoordinator.java:57–66。PUT 时已经持有历史行锁，进入 importCities 才取全局写锁，STAT 时仍持有两把锁。慢存储、逐行 flush、连接池上限都会影响吞吐。增加连接数无法消除全局写锁。

### 23. Почему JMeter показывает 10% ошибок? 实验二的场景还通过吗？

**口答** Из 40 HTTP-запросов только шесть были импортами. Два вернули 201, два — ожидаемый 400 и два — ожидаемый 409. Бизнес-проверки прошли.

jmeter/scenarios/04-import.jmx 与 docs/verification/jmeter/04-import/database-and-http.json。历史记录为 2 条 SUCCEEDED、4 条 FAILED，最终 2 个城市、2 组坐标、2 位州长，errors 为空。40 不是并发用户数。报告中四套计划合计 156 个 HTTP 样本。单独的并发故障实验为 201、201、500，不能混作同一组结果。

## 四、Apache Commons DBCP2

### 24. Где создаётся пул? Почему я не вижу new BasicDataSource()?

**口答** Spring Boot создаёт DataSource по spring.datasource.type. В Gradle я исключил HikariCP из JDBC-стартера и подключил commons-dbcp2.

build.gradle:21–26、application.yml:8–24、config/PersistenceConfig.java:22–24。运行时用 web/DiagnosticsController.java:33–38 的 GET /api/admin/pool，通过 unwrap(BasicDataSource.class) 读取实际类型、active、idle、maxTotal、maxWaitMillis。依赖列表本身不能证明当前用的池。

### 25. Что произойдёт при одиннадцатом запросе? 这些参数各管什么？

**口答** Если все десять соединений заняты, следующий запрос на получение соединения ждёт освобождения до пяти секунд при стандартных настройках.

| application.yml 默认值 | 含义 |
|---|---|
| initial-size 2、min-idle 2、max-idle 5 | 初始连接数、维护时的空闲目标下限、允许保留的空闲上限 |
| max-total 10、max-wait-millis 5000 | 总连接上限、耗尽时借连接等待时间。HTTP 请求数不等于持有连接数 |
| test-on-borrow、test-while-idle 均 true | 借出和空闲维护时验证，维护间隔 30000 ms |
| validation-query SELECT 1、timeout 2 s | 检查连接是否可用，验证查询有独立超时 |
| connectTimeout 3 s、socketTimeout 15 s | PostgreSQL 驱动建连和网络读取超时 |

可由环境覆盖。docs/VERIFICATION.md 的专门测试使用两条连接，第三个导入约 391 ms 后 503，不能用这个时间解释默认 5 秒。

### 26. Кто возвращает соединение в пул? 每次 close 都断开 TCP 吗？

**口答** После завершения транзакции Spring и Hibernate освобождают ресурсы. Закрытие логического соединения обычно возвращает его в пул.

业务方法没有自己创建并长期保存 Connection。归还后 active 下降，idle 可能上升。坏连接、超出空闲上限或关闭连接池时可以物理关闭。现场比较请求前后池指标。

## 五、Hibernate L2、Ehcache 与 Spring AOP

### 27. Покажите всю цепочку от HTTP до Ehcache. 缓存究竟在哪被读取？

**口答** Контроллер вызывает CityService.get, затем репозиторий вызывает EntityManager.find. Hibernate сам обращается к L2 через JCache, провайдером служит Ehcache.

web/ApiController.java:77–79 → service/CityService.java:28–35 → repository/ObjectRepository.java:50–52。config/PersistenceConfig.java:27–36 开启 L2、关闭查询缓存、指定 JCache、EhcacheCachingProvider、/ehcache.xml 和统计。未配置区域策略为 fail。没有手写 cache.get，也没有使用 Spring 方法结果缓存。

### 28. Почему только Coordinates? Почему список всё равно делает SQL?

**口答** Включён ENABLE_SELECTIVE. Только Coordinates помечен @Cacheable и @Cache. Результаты запросов не кэшируются.

domain/Coordinates.java:12–20。按主键读取坐标适合单独展示命中。City、Human 未显式启用。列表仍可能查询数据库，不能用刷新列表证明二级缓存无效。选择该实体的好处是演示范围明确，源码无法证明它是访问最频繁的实体。

### 29. Где физически хранятся данные? TTL и размер?

**口答** Регион coordinates хранит до тысячи записей в куче JVM. TTL составляет 300 секунд. Хранение вне кучи и на диске не настроено.

ehcache.xml:5–14。1000 是条目数，非 MB。TTL 是生命周期，非每次读取都延长的空闲计时。容量压力可能导致提前淘汰。重启后本地缓存不保留，多 JVM 也没有配置共享区域。

### 30. Как доказать, что сработал L2, а не L1?

**口答** Я выполняю два отдельных HTTP-запроса по одному id в разных контекстах персистентности и сравниваю счётчики региона и SQL.

L1 属于持久化上下文，L2 可跨上下文共享。选数据库已有、缓存未热的坐标，连续两次 GET /api/coordinates/{id}。第一次预期 miss、SQL、put，第二次 hit。刚创建的对象可能已入缓存。用干净环境比较增量，历史测试的 SQL prepare 次数为 0 → 1 → 1。

### 31. Где реализовано включение логирования через AOP? Покажите pointcut.

**口答** Аспект CacheStatisticsAspect использует @AfterReturning для CityService.get. После успешного вызова он проверяет тип сущности и флаг AtomicBoolean.

service/CacheStatisticsAspect.java:17–55。execution 匹配 get，args 绑定 type、id。只有 Coordinates 且开关开启才打印。web/DiagnosticsController.java:20–29 的 PUT /api/admin/cache-statistics 接收 JSON 布尔值 true 或 false，GET 读快照。config/SecurityConfig.java:35 要求 ADMIN。默认日志关闭。

### 32. Если выключить логирование, исчезнут hits? 为什么用 AtomicBoolean？

**口答** Флаг управляет только выводом в журнал. Hibernate продолжает собирать статистику, а кэш продолжает работать.

service/CacheStatisticsAspect.java:30–46。AtomicBoolean 让不同请求线程可见共享开关，范围为当前应用实例，重启按配置初始化。它不提供跨实例同步，也不能让多个统计值成为原子快照。历史验证中关日志后 hit 又增加 1，日志仍为 2 行。

### 33. Один лог означает одно попадание? Что именно измеряется?

**口答** Это накопительные счётчики региона, а не результат одного запроса. Доля попаданий равна hits / (hits + misses) × 100%.

service/CacheStatisticsAspect.java:40–55。分母为零时给 0。put 是写入缓存。preparedStatements 来自整个 SessionFactory。并发时其他请求也会改变计数。找不到对象时 get 抛异常，AfterReturning 不执行。类内 this.get 绕过代理也可能没有日志，Hibernate 仍能访问缓存。

### 34. Что даёт READ_WRITE? Что если изменить строку напрямую через SQL?

**口答** READ_WRITE координирует чтение и обновление кэша при изменениях через Hibernate. Прямой SQL вне Hibernate может оставить устаревшую запись.

domain/Coordinates.java:13、20。缓存并发策略、实体版本、数据库隔离级别分别解决不同问题。外部写入后可显式驱逐对应条目或等过期。不能承诺任意外部修改都即时可见。

## 六、最后两分钟的现场检查

### 35. Как вы докажете согласованность после сбоя и завершите демонстрацию?

**口答** Я сверяю журнал, фактические строки в трёх таблицах и ключи в MinIO. После демонстрации останавливаю все запущенные мной сервисы и проверяю порты.

1. 用独特城市名、坐标和州长识别本次数据。成功时对比原文件和下载文件哈希。失败时先看待决状态，恢复后再看最终状态，确认以前成功的对象仍可下载。
2. 展示 docs/VERIFICATION.md 和 docs/verification/faults-and-storage.json。脚本与浏览器操作见 docs/DEMO_ZH_RU.md。这里引用的是项目既有验证记录。
3. Helios 在项目目录依次运行 `sh scripts/run-helios.sh stop`、`sh scripts/run-helios.sh status`，用 `sockstat -46l -P tcp -p 18191,18192,19000,19001` 查监听。Windows 前台脚本用 Ctrl+C。结束 JMeter、专用数据库、MinIO、应用和自建隧道，核对实际进程。不要停止学校共享数据库。


