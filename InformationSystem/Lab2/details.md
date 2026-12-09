1. 如何在psql中运行函数：`select func()`
   
-- 查看指定 schema 下的函数（psql 命令）
\df s407959.*

-- 查看函数定义（psql 命令）
\sf s407959.average_elevation

-- 调用无参数、返回普通结果的函数
SELECT s407959.average_elevation();

-- 查看当前搜索路径
SHOW search_path;

-- 查看表结构中的触发器
SELECT tgname
FROM pg_trigger
WHERE tgrelid = 's407959.city'::regclass
  AND NOT tgisinternal;

`GROUP BY`：将具有相同分组键的记录归为一组，用于分组统计 Группируйте записи с одинаковым ключом группировки — это необходимо для получения сводной статистики.  
`ORDER BY`：按照指定字段或表达式对查询结果排序 Сортируйте результаты запроса на основе указанных полей или выражений.

`ASC` 升序 По возрастанию
`DESC` 降序 По убыванию

`power` 返回给指定表达式乘指定次方的值 Возвращает значение указанного выражения, возведенное в указанную степень.

`RAISE EXCEPTION` sql中抛出异常


2. 如何设置管理员：
```
SELECT username, is_admin
FROM s407959.app_user;

UPDATE s407959.app_user
SET is_admin = true
WHERE username = 'urname';
```

3. 转发端口启动+jmeter测试：
```
ssh -p 2222 -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8080:127.0.0.1:18091 -L 127.0.0.1:8081:127.0.0.1:18091 s407959@helios.cs.ifmo.ru

yDqY-9700

sh run-helios.sh

sh run-jmeter.sh --school-schema s407959 --reuse-school-schema

##隔离级别
sh run-isolation.sh --school-schema s407959 --reuse-school-schema --group A
sh run-isolation.sh --school-schema s407959 --reuse-school-schema --group C
```

4. 查看数据库：
```
psql -h pg -p 5432 -U s407959 -d studs -W
```