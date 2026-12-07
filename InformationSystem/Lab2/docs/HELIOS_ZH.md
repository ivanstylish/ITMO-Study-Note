# Helios FreeBSD 部署

Helios 复用 Lab 1 的 SSH 入口和学校 PostgreSQL。Lab 2 使用单独的远程目录、应用端口和数据库 schema。

| 用途 | 地址或名称 |
| --- | --- |
| SSH 登录 | `s407959@helios.cs.ifmo.ru`，端口 `2222` |
| PostgreSQL | Helios 内部地址 `pg:5432/studs` |
| Lab 2 schema | `s407959_lab2` |
| Lab 2 网页 | Helios 的 `127.0.0.1:18091`，通过 SSH 隧道访问 |
| Lab 2 文件目录 | `~/InformationSystem/Lab2` |

## 1. 本地打包与上传

在 Windows 的 Lab 2 项目根目录执行。脚本上传 JAR 和启动脚本，在 Helios 前台启动一个应用，并将本地 `8080`、`8081` 同时转发到远端 `18091`。

```powershell
.\gradlew.bat bootJar
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\deploy-helios.ps1
```

在终端输入 SSH 认证和学校 PostgreSQL 密码。看到 `Started CityApplication` 后保持终端打开。可用 `-DbSchema` 指定学校授权的独立 schema，用 `-ClientPortA 8082 -ClientPortB 8083` 更换本地端口。若 JAR 已上传，`-StartOnly` 更新远端启动脚本并使用已有 JAR。`-IdentityFile` 接受 SSH 私钥文件路径。

下面是同一流程的手动命令，适合排查连接或权限问题。

```powershell
.\gradlew.bat test bootJar
ssh -p 2222 s407959@helios.cs.ifmo.ru 'mkdir -p ~/InformationSystem/Lab2/build/libs ~/InformationSystem/Lab2/scripts'
scp -P 2222 .\build\libs\city-lab2.jar s407959@helios.cs.ifmo.ru:~/InformationSystem/Lab2/build/libs/
scp -P 2222 .\scripts\run-helios.sh s407959@helios.cs.ifmo.ru:~/InformationSystem/Lab2/scripts/
```

应用和网页已打进同一个 JAR。个人的 `config/local.properties` 只用于 Windows 本地启动。

## 2. 在 FreeBSD 上启动

```powershell
ssh -p 2222 s407959@helios.cs.ifmo.ru
```

登录成功后在远端执行。

```sh
uname -s
cd ~/InformationSystem/Lab2
psql -h pg -d studs -U s407959 -c "SELECT current_user, has_database_privilege(current_user, current_database(), 'CREATE') AS can_create_schema;"
sh scripts/run-helios.sh
```

脚本优先使用 FreeBSD 的 `/usr/local/openjdk17/bin/java`，否则使用 PATH 上的 Java。需使用 Java 17 或更高兼容版本。Helios 上观察到默认 JVM 尝试预留约 30 GB 堆导致启动失败。脚本将 Java 堆上限设为 256 MB，并限制元空间和代码缓存。脚本交互读取学校 PostgreSQL 密码，输入时不回显。

有创建 schema 权限时，Flyway 第一次启动在 `s407959_lab2` 应用 V1–V5。若学校账号缺少 CREATE 权限，请使用学校分配的**空且独立** Lab 2 schema，并在启动前用 `env DB_SCHEMA=已授权的schema sh scripts/run-helios.sh` 指定。严禁将空库初始化指向已有 Lab 1 表的 schema。无需创建学校数据库，数据库名保持 `studs`。

等待出现 `Started CityApplication`。首次调试时保留前台终端，可以直接看到连接、权限、迁移和端口错误。服务器另一窗口可执行 `curl -fsS http://127.0.0.1:18091/login -o /dev/null` 检查页面。

## 3. 浏览器连接 Helios

若使用手动部署方式，在 Windows 另开终端，同时让远端程序保持运行。

```powershell
ssh -p 2222 -N -o ExitOnForwardFailure=yes `
  -L 127.0.0.1:8080:127.0.0.1:18091 `
  -L 127.0.0.1:8081:127.0.0.1:18091 `
  s407959@helios.cs.ifmo.ru
```

在普通窗口打开 [客户端 A](http://localhost:8080/login)，在无痕窗口或独立浏览器配置文件打开 [客户端 B](http://localhost:8081/login)。同一域名下的 Cookie 会跨端口共享，因此应使用隔离的浏览器会话。两条转发连接同一个远端应用和 schema。若本地 IDEA 占用了 8080，改转发窗口的本地端口。

两个客户端分别注册 Lab 2 账号。在实际的 Lab 2 schema 下查询账号并授权演示账号，修改后重新登录。

```sql
SELECT current_schema();
SELECT username, is_admin FROM s407959_lab2.app_user ORDER BY username;
UPDATE s407959_lab2.app_user SET is_admin = true WHERE username = 'your_registered_admin';
```

学校 schema 用于双客户端演示。JMeter 和集成测试使用 Windows 本地的 `city_lab2_test`。现场依次验证增删改、成功导入同步、失败导入回滚、名称及坐标冲突、版本冲突和历史可见范围。

2026-12-05 的 Helios 非交互探测返回 `Permission denied (publickey,keyboard-interactive)`，独立 schema 权限及双端口远程访问尚待认证后验证。
