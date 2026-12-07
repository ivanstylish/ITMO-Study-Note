# SPARQL 阶段答辩｜Защита этапа SPARQL

用法：粗体俄语可以直接说，下方中文是对应翻译。现场把问题拆成「我做了什么 → 我展示什么 → 结果怎么解释」。

## 0. 开场（约 25 秒）

**RU:** На этом этапе я сформулировал восемь компетентностных вопросов к графу знаний League of Legends и написал для них SPARQL-запросы. Затем я сделал скрипт на Python с RDFLib, который выбирает нужный OWL-файл, выполняет запрос и выводит таблицу. Сейчас я покажу три случая: поиск по фактам, поиск по результатам логического вывода и вычисление максимума.

**中：** 这一阶段我为《英雄联盟》知识图谱设计了八个能力问题，并为每个问题写了 SPARQL 查询。我用 Python 和 RDFLib 写了一个脚本，自动选择需要的 OWL 文件、运行查询并输出表格。下面展示三个例子：查已有事实、查推理结果，以及计算最大值。

## 1. 现场先展示什么

- 打开 `sparql\`，给老师看 8 个 `.rq` 文件和 `run_queries.py`。每个查询第一行是俄语能力问题。
- 主讲 **Q01、Q02、Q05**，分别演示多条件匹配、查询推理结果和保留所有并列最大值。演示全套时，移除命令末尾的 `1 2 5`。
- `run_queries.py` 已指向当前项目的本体目录。下面用本机 Python 3.12 和项目现有的 RDFLib 包运行，结束后恢复 `PYTHONPATH`。

```powershell
Set-Location 'D:\Study-Note\KnowledgeGraphs'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$previousPythonPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = (Resolve-Path '.\ontology\ontology\.venv\Lib\site-packages').Path
    python -B '.\sparql\run_queries.py' 1 2 5
} finally {
    $env:PYTHONPATH = $previousPythonPath
}
```

脚本每题先显示题号、OWL 文件和行数，再打印俄语原题、表头和结果。每次运行中，同一个 OWL 文件只加载一次。若当前解释器已安装 RDFLib，可以直接执行 `python -B '.\sparql\run_queries.py' 1 2 5`。

## 2. 八题逐条讲解

俄语段可直接口述，中文段用来理解。Q01、Q02、Q05 是主讲题，其余按老师提问展开。

### Q01｜哪些法师既能给友军护盾，又能用另一个技能控制敌人移动？


> **语句速读：** `PREFIX lol:` 缩写命名空间；`SELECT` 决定结果列，`WHERE` 匹配图模式；`a` 是 `rdf:type`，分号复用主语、逗号复用主语与谓词。变量名相同，表示两条模式必须连接到同一个值。Q02/Q07 使用推理图，其余使用普通图。

**原始查询 `01_mage_shield_and_movement_control.rq`**

```sparql
PREFIX lol: <https://example.org/lol-ontology#>

SELECT DISTINCT ?champion ?name ?shieldAbility ?controlAbility ?controlMechanic
WHERE {
  ?champion a lol:Champion ; lol:name ?name ;
            lol:hasCategory lol:Category_Mage ;
            lol:hasAbility ?shieldAbility, ?controlAbility .
  ?shieldAbility lol:hasEffect ?shieldEffect .
  ?shieldEffect lol:hasMechanic lol:Shield ;
                lol:hasTargetType lol:Ally .
  ?controlAbility lol:hasEffect ?controlEffect .
  ?controlEffect lol:hasMechanic ?controlMechanic ;
                 lol:hasTargetType lol:Enemy .
  ?controlMechanic a lol:MovementControlMechanic .
  FILTER (?shieldAbility != ?controlAbility)
}
ORDER BY ?champion ?shieldAbility ?controlAbility ?controlMechanic
```

**主要语句与答案**

- `a lol:Champion` 限制节点类型，`hasCategory lol:Category_Mage` 只留下法师。用同一个 `?champion` 绑定两个技能变量，逗号表示两条都要匹配。
- `?shieldAbility → hasEffect → ?shieldEffect` 找机制为 `Shield`、目标为 `Ally` 的效果；另一支找目标为 `Enemy` 且机制类型为 `MovementControlMechanic` 的效果。
- `FILTER (?shieldAbility != ?controlAbility)` 保证不是同一技能；`DISTINCT` 对整行去重，不按英雄去重，`ORDER BY` 只排序。
- **结果：7 行、3 名英雄。** Karma E 护盾，Q 减速、W 禁锢；Lux W 护盾，E 减速、Q 禁锢；Morgana E 护盾，Q 禁锢、R 减速和眩晕。俄语：Три чемпиона, но семь комбинаций умений и механик.

**Разбор основных блоков запроса (RU)**

Общее: `PREFIX` задаёт сокращение для пространства имён, `SELECT` выбирает столбцы, `WHERE` задаёт шаблоны графа. `a` означает `rdf:type`; `;` сохраняет тот же субъект, а `,` — тот же субъект и предикат. Одинаковая переменная связывает шаблоны одним значением.

- `a lol:Champion` выбирает только чемпионов, а `hasCategory lol:Category_Mage` оставляет магов. Два объекта после `hasAbility` означают, что оба умения принадлежат одному чемпиону.
- Первая ветка `hasEffect` ищет эффект `Shield` для `Ally`. Вторая ветка ищет эффект для `Enemy`, причём его механика должна относиться к типу `MovementControlMechanic`.
- `FILTER (?shieldAbility != ?controlAbility)` требует два разных умения. `DISTINCT` убирает дубликаты всей строки, а `ORDER BY` только сортирует результат. Поэтому семь строк означают семь комбинаций у трёх чемпионов.

**看代码：** `Mage`、`Shield + Ally`、`MovementControlMechanic + Enemy`，以及比较两个技能 ID 的 `FILTER`。

**RU:** Я выбираю чемпионов категории Mage. Одно умение должно давать союзнику щит, а другое — ограничивать передвижение противника. Запрос вернул семь сочетаний для трёх чемпионов: Кармы, Люкс и Морганы. Например, у Люкс W даёт щит союзнику, Q обездвиживает врага, а E замедляет его.

**中：** 查到 3 位英雄、7 种组合。卡尔玛 E 给盾，Q 减速、W 定身。拉克丝 W 给盾，Q 定身、E 减速。莫甘娜 E 给盾，Q 定身、R 有减速和眩晕，所以 R 单独贡献两行。每行代表「英雄、护盾技能、控制技能、控制机制」的一种组合。

### Q02｜拉克丝的被动在哪个技能槽？


**原始查询 `02_lux_passive_slot.rq`**

```sparql
PREFIX lol: <https://example.org/lol-ontology#>

SELECT ?slot ?ability ?abilityName
WHERE {
  ?ability a lol:PassiveAbility ;
           lol:isAbilityOf lol:Lux ;
           lol:slot ?slot ;
           lol:name ?abilityName .
}
```

**主要语句与答案**

- `a lol:PassiveAbility` 限定被动；`isAbilityOf lol:Lux` 找技能到拉克丝的归属方向，是 `hasAbility` 的反向属性。此题使用推理版 OWL。
- `slot ?slot`、`name ?abilityName` 分别读取槽位和名称，`SELECT` 同时返回技能 ID。
- **结果：P / Lux_P / Иллюминация。** 俄语：Пассивное умение Люкс «Иллюминация» находится в слоте P.

**Разбор основных блоков запроса (RU)**

- `a lol:PassiveAbility` оставляет только пассивные умения. `isAbilityOf lol:Lux` указывает, что умение принадлежит Люкс. Это обратное свойство к `hasAbility`, поэтому используется граф после логического вывода.
- `slot ?slot` и `name ?abilityName` читают слот и название; `SELECT` возвращает и идентификатор умения. Ответ: `P`, `Lux_P`, «Иллюминация».

**看代码：** `PassiveAbility`、`isAbilityOf lol:Lux`。输出依次是槽位、技能 ID、技能俄语名。

**RU:** Пассивное умение Люкс «Иллюминация» находится в слоте P. В исходной онтологии записано, что у Люкс есть это умение. HermiT выводит обратную связь: умение принадлежит Люкс. RDFLib читает уже сохранённый результат вывода.

**中：** 唯一一行是 `P / Lux_P / Иллюминация`。原图用 `hasAbility` 表示「拉克丝拥有该技能」，查询用 HermiT 推导并保存的反向关系 `isAbilityOf` 从技能查回英雄，所以脚本读取推理图。

### Q03｜已标注的治疗效果作用于谁，在什么条件下生效？


**原始查询 `03_healing_targets_and_conditions.rq`**

```sparql
PREFIX lol: <https://example.org/lol-ontology#>

SELECT ?champion ?championName ?ability ?slot ?abilityName ?target ?condition
WHERE {
  VALUES ?target { lol:Self lol:Ally }
  ?champion a lol:Champion ;
            lol:name ?championName ;
            lol:hasAbility ?ability .
  ?ability lol:slot ?slot ;
           lol:name ?abilityName ;
           lol:hasEffect ?effect .
  ?effect lol:hasMechanic lol:Heal ;
          lol:hasTargetType ?target ;
          lol:conditionText ?condition .
}
ORDER BY ?champion ?slot ?target
```

**主要语句与答案**

- `VALUES ?target { lol:Self lol:Ally }` 只允许自身或盟友；沿 `Champion → hasAbility → hasEffect` 连到具体效果。
- `hasMechanic lol:Heal` 只选治疗；`hasTargetType ?target` 与 `conditionText ?condition` 从同一条效果取目标与条件，名称和槽位从技能取。最后按英雄、槽位、目标排序。
- **结果：2 行，都是 Self。** Karma W 仅在 R（Mantra）强化后自疗；Morgana P 对英雄、大型小兵或中大型野怪造成伤害时自疗。没有返回 Ally，只能说明当前标注里没有匹配项。俄语：В размеченных данных оба эффекта лечения направлены на самого чемпиона.

**Разбор основных блоков запроса (RU)**

- `VALUES ?target { lol:Self lol:Ally }` задаёт два допустимых типа целей: самого чемпиона и союзника.
- Через `hasAbility` и `hasEffect` запрос доходит до каждого эффекта. `hasMechanic lol:Heal` оставляет только лечение, а `hasTargetType` и `conditionText` берут цель и условие у одного и того же эффекта.
- Найдены два эффекта самолечения: усиленное W Кармы и пассивное умение Морганы. Это результат для размеченных данных, а не утверждение обо всей игре.

**看代码：** `VALUES` 限制目标为 `Self` 或 `Ally`，`Heal` 匹配治疗，`conditionText` 返回条件。

**RU:** Найдены два эффекта, оба лечат самого чемпиона. Карма лечит себя умением W только при усилении Мантрой. Пассивное умение Морганы лечит её, когда она наносит урон чемпионам, большим миньонам или средним и большим лесным монстрам. В размеченной части графа лечение союзников по этому запросу не найдено.

**中：** 两行目标都是 `Self`。卡尔玛 W 只有受 R「梵咒」强化时才自疗。莫甘娜被动在她对英雄、大型小兵或中大型野怪造成伤害时治疗自身。当前标注范围内没有匹配到 `Ally` 治疗。

### Q04｜谁能保护友军免控，条件和证据是什么？


**原始查询 `04_ally_control_immunity.rq`**

```sparql
PREFIX lol: <https://example.org/lol-ontology#>

SELECT ?champion ?championName ?ability ?slot ?abilityName ?condition ?evidenceField ?evidence ?source
WHERE {
  ?champion a lol:Champion ;
            lol:name ?championName ;
            lol:hasAbility ?ability .
  ?ability lol:slot ?slot ;
           lol:name ?abilityName ;
           lol:hasEffect ?effect .
  ?effect lol:hasMechanic lol:ControlImmunity ;
          lol:hasTargetType lol:Ally ;
          lol:conditionText ?condition ;
          lol:evidenceField ?evidenceField ;
          lol:evidenceText ?evidence ;
          lol:hasSource/lol:sourceURL ?source .
}
ORDER BY ?champion ?ability ?source
```

**主要语句与答案**

- 沿英雄、技能、效果找 `hasMechanic lol:ControlImmunity` 且 `hasTargetType lol:Ally` 的记录。不是所有护盾都算免控。
- `conditionText` 是生效条件；`evidenceField` 和 `evidenceText` 是资料字段与原文；`hasSource/lol:sourceURL` 是两步路径，从效果走到来源节点再取网址。
- **结果：Morgana E「黑暗之盾」**，屏障被打破前阻挡标注的控制效果；证据来自 `description_text`，来源是 Riot Data Dragon 的 Morgana JSON。俄语：Щит Морганы блокирует указанные эффекты контроля, пока барьер не разрушен.

**Разбор основных блоков запроса (RU)**

- `hasMechanic lol:ControlImmunity` и `hasTargetType lol:Ally` ищут именно защиту союзника от контроля, а не любой щит.
- `conditionText` содержит условие действия. `evidenceField` называет поле источника, `evidenceText` возвращает текст. Путь `hasSource/lol:sourceURL` сначала ведёт к узлу источника, затем к его URL.
- Найдено E Морганы: щит блокирует указанные эффекты контроля, пока барьер не разрушен. Источник: поле `description_text` в Riot Data Dragon.

**看代码：** `ControlImmunity + Ally`，以及 `conditionText`、`evidenceText` 和 `hasSource/sourceURL`。

**RU:** Запрос вернул один ответ: E Морганы, «Черный щит». Барьер защищает союзника от указанных эффектов контроля, пока не будет уничтожен. В результате также есть текст описания умения и ссылка на файл Morgana.json из Data Dragon.

**中：** 唯一结果是莫甘娜 E「黑暗之盾」。屏障未被摧毁时，它会阻挡描述中提到的控制效果。输出还给出证据字段 `description_text`、俄语描述原文和 Data Dragon 16.20.1 的 `Morgana.json` 源地址。查询从图谱读取这些证据字段。

### Q05｜同时属于 Mage 和 Support 的英雄，谁的基础移速最高？


**原始查询 `05_fastest_mage_support.rq`**

```sparql
PREFIX lol: <https://example.org/lol-ontology#>

SELECT ?champion ?name ?speed
WHERE {
  {
    SELECT (MAX(?candidateSpeed) AS ?maxSpeed)
    WHERE {
      ?candidate a lol:Champion ;
                 lol:hasCategory lol:Category_Mage, lol:Category_Support ;
                 lol:baseMoveSpeed ?candidateSpeed .
    }
  }
  ?champion a lol:Champion ;
            lol:hasCategory lol:Category_Mage, lol:Category_Support ;
            lol:name ?name ;
            lol:baseMoveSpeed ?speed .
  FILTER (?speed = ?maxSpeed)
}
ORDER BY ?champion
```

**主要语句与答案**

- `hasCategory lol:Category_Mage, lol:Category_Support` 要求同时拥有两个标签，不是二选一。
- 内层 `MAX(?candidateSpeed)` 算最大基础移速；外层再次在相同条件下找英雄，用 `FILTER (?speed = ?maxSpeed)` 保留所有并列。只用 `LIMIT 1` 会丢掉并列。
- **结果：340，6 名并列。** Brand、Heimerdinger、Neeko、Vel’Koz、Xerath、Zyra。俄语：Максимум 340, и его делят шесть чемпионов.

**Разбор основных блоков запроса (RU)**

- `hasCategory lol:Category_Mage, lol:Category_Support` требует обе категории одновременно.
- Вложенный `SELECT` с `MAX(?candidateSpeed)` вычисляет максимальную базовую скорость. Внешний запрос сравнивает скорость каждого подходящего чемпиона с этим максимумом через `FILTER (?speed = ?maxSpeed)`.
- Мы не используем `LIMIT 1`: нужно вернуть всех, кто делит первое место. Шесть чемпионов имеют скорость 340.

**看代码：** 内层 `MAX` 求最大值，外层用 `FILTER (?speed = ?maxSpeed)` 保留所有并列。

**RU:** Я беру чемпионов, у которых указаны обе категории, Mage и Support. Подзапрос находит максимальную базовую скорость — 340. Внешний запрос возвращает всех шестерых с этой скоростью: Брэнда, Хеймердингера, Нико, Вел’Коза, Зерата и Зайру.

**中：** 最高基础移速是 340，布兰德、黑默丁格、妮蔻、维克兹、泽拉斯、婕拉六人并列。只展示排序后的第一行会漏掉其余五人。

### Q06｜卡尔玛的已标注技能效果有哪些机制、目标与条件？


**原始查询 `06_karma_ability_effects.rq`**

```sparql
PREFIX lol: <https://example.org/lol-ontology#>

SELECT ?slot ?abilityName ?effect ?mechanicName ?targetName ?condition
WHERE {
  lol:Karma a lol:Champion ;
            lol:hasAbility ?ability .
  ?ability lol:slot ?slot ;
           lol:name ?abilityName ;
           lol:hasEffect ?effect .
  ?effect lol:hasMechanic ?mechanic ;
          lol:hasTargetType ?target ;
          lol:conditionText ?condition .
  ?mechanic lol:name ?mechanicName .
  ?target lol:name ?targetName .
}
ORDER BY ?slot ?effect
```

**主要语句与答案**

- `lol:Karma` 固定英雄；`hasAbility`、`hasEffect` 依次枚举技能与各自的效果节点，每一行对应一个标注效果。
- 读取技能槽、技能名、条件原文；通过 `?mechanic lol:name ?mechanicName` 和 `?target lol:name ?targetName` 连接到人类可读名称。排序是槽位字面值、效果 ID。
- **结果：10 条。** P 缩减 R 冷却；Q 对敌伤害、减速；W 对敌伤害、显形、保持连接后禁锢，强化时自疗；E 给友军护盾、加速，强化后可作用附近友军；R 强化 8 秒内使用的下一个技能。俄语：Десять строк — это эффекты, а не десять разных умений.

**Разбор основных блоков запроса (RU)**

- `lol:Karma` фиксирует чемпиона. Через `hasAbility` и `hasEffect` я перечисляю её умения и каждый размеченный эффект.
- `slot` и `name` читают слот и название умения; `conditionText` даёт условие эффекта. Два шаблона с `lol:name` преобразуют идентификаторы механики и цели в читаемые названия.
- `ORDER BY ?slot ?effect` сортирует строки по тексту слота и идентификатору эффекта. Получено десять эффектов, а не десять умений.

**看代码：** 从 `lol:Karma` 沿 `hasAbility`、`hasEffect` 找到效果节点，再取机制、目标的名称和条件。每行对应一个效果。

**RU:** У Кармы пять слотов и десять размеченных эффектов. P сокращает перезарядку Мантры, Q наносит урон и замедляет врагов, E даёт союзнику щит и ускорение, а R усиливает следующее умение. У W четыре эффекта: урон, раскрытие и обездвиживание врага, а при усилении Мантрой — лечение самой Кармы.

**中：** 共 5 个槽位、10 个效果。终端列出每项效果的独立 ID。答辩时可以用 W 说明同一个技能如何按机制、目标和条件拆成多行。

| 槽位 | 行数 | 每组结果怎么讲 |
| --- | ---: | --- |
| P | 1 | 技能造成伤害时，缩短自身「梵咒」的冷却。 |
| Q | 2 | 能量弹命中后对敌人造成伤害和减速。伤害条目提到首个命中目标及其附近敌人。 |
| W | 4 | 连线造成伤害并持续暴露目标。连线维持到延迟结束时定身，梵咒强化后还会治疗自身。 |
| E | 2 | 给友军护盾和加速，梵咒强化时效果扩展到附近友军。 |
| R | 1 | 强化卡尔玛在 8 秒内施放的下一个技能。 |

### Q07｜哪些技能同时有自身效果和对敌效果？


**原始查询 `07_self_and_enemy_effects.rq`**

```sparql
PREFIX lol: <https://example.org/lol-ontology#>

SELECT DISTINCT ?champion ?ability ?selfMechanic ?enemyMechanic
WHERE {
  ?champion a lol:Champion ;
            lol:hasAbility ?ability .
  ?selfEffect lol:effectOf ?ability ;
              lol:hasTargetType lol:Self ;
              lol:hasMechanic ?selfMechanic .
  ?enemyEffect lol:effectOf ?ability ;
               lol:hasTargetType lol:Enemy ;
               lol:hasMechanic ?enemyMechanic .
}
ORDER BY ?champion ?ability ?selfMechanic ?enemyMechanic
```

**主要语句与答案**

- 先用 `hasAbility` 找英雄拥有的技能。两条效果模式都通过 `effectOf ?ability` 绑定同一个技能，一条目标 `Self`，一条目标 `Enemy`。
- `effectOf` 是 `hasEffect` 的反向属性，脚本用推理版。返回的是两边机制组合，`DISTINCT` 去掉重复组合；不表示这些效果必须在同一次施法或同一条件下同时触发。
- **结果：6 行、2 个技能。** Karma W 自疗（需强化），对敌伤害、显形、禁锢；Morgana R 自身加速，对敌伤害、减速、眩晕。俄语：Два умения и шесть пар механик.

**Разбор основных блоков запроса (RU)**

- `hasAbility` связывает чемпиона с умением. Два узла эффектов через `effectOf ?ability` ссылаются на одно и то же умение: у первого цель `Self`, у второго `Enemy`.
- `effectOf` обратно к `hasEffect`, поэтому используется граф после логического вывода. `DISTINCT` убирает повторяющиеся пары механик.
- Получено шесть пар механик для W Кармы и R Морганы. Запрос не проверяет, срабатывают ли эти эффекты одновременно или при одинаковых условиях.

**看代码：** 两个效果节点都用 `effectOf` 指向同一个 `?ability`，目标分别匹配 `Self` 和 `Enemy`。

**RU:** Найдены два умения. Пары для W Кармы объединяют самолечение с уроном, раскрытием или обездвиживанием врага. Пары для R Морганы объединяют её ускорение с уроном, замедлением или оглушением врага. Это шесть строк, по три пары на умение. Как и во втором запросе, здесь используется выведенная обратная связь.

**中：** 卡尔玛 W 的自疗分别与伤害、暴露、定身配对。莫甘娜 R 的自身加速分别与伤害、减速、眩晕配对。共 2 个技能、6 个机制组合。查询只判断效果是否挂在同一技能下，Q03 和 Q06 的条件列可用于说明卡尔玛 W 的自疗需要梵咒强化。

### Q08｜各类别有多少能量英雄？


**原始查询 `08_energy_champions_by_category.rq`**

```sparql
PREFIX lol: <https://example.org/lol-ontology#>

SELECT ?category (COUNT(DISTINCT ?champion) AS ?championCount)
WHERE {
  ?champion a lol:Champion ;
            lol:resourceType ?resource ;
            lol:hasCategory ?category .
  FILTER (STR(?resource) = "Энергия")
}
GROUP BY ?category
ORDER BY DESC(?championCount) ?category
```

**主要语句与答案**

- `resourceType ?resource` 取资源字段，`STR(?resource) = Энергия` 对俄文词面做比较；`hasCategory ?category` 展开英雄所属类别。
- `GROUP BY ?category` 按类别分组，`COUNT(DISTINCT ?champion)` 组内按英雄去重；`ORDER BY DESC(?championCount) ?category` 人数降序，同人数按类别排序。
- **结果：Assassin 4、Fighter 2、Mage 1、Tank 1。** 双标签英雄可跨类别计入，所以不能把四行相加当全局人数；无匹配的类别不会显示。俄语：Внутри категории чемпионы считаются без повторов, но один чемпион может входить в несколько категорий.

**Разбор основных блоков запроса (RU)**

- `STR(?resource) = Энергия` сравнивает текстовое значение ресурса. `hasCategory ?category` связывает каждого найденного чемпиона с его категориями.
- `GROUP BY ?category` создаёт группы по категориям, а `COUNT(DISTINCT ?champion)` считает уникальных чемпионов внутри каждой группы. `ORDER BY DESC(?championCount) ?category` сортирует по числу чемпионов вниз, а при равенстве — по категории.
- Результат: Assassin — 4, Fighter — 2, Mage — 1, Tank — 1. Один чемпион может учитываться в нескольких категориях, поэтому эти числа нельзя складывать для получения общего количества.

**看代码：** 按俄语资源值 `Энергия` 筛选，用 `GROUP BY` 按类别分组，再用 `COUNT(DISTINCT ?champion)` 统计各组的不同英雄。

**RU:** В категории Assassin четыре чемпиона с энергией, в Fighter — два, в Mage и Tank — по одному. Внутри категории каждый чемпион считается один раз. Если чемпион относится к нескольким категориям, он учитывается в каждой из них.

**中：** 刺客 4、战士 2、法师 1、坦克 1。各组人数可以重叠，合计 8 表示 8 次类别归属。结果只列出有匹配英雄的类别，每行表示一个类别。

## 3. 八题结果速查

| 题号 | 实际展示的结论 | 图 |
| --- | --- | --- |
| Q01 | 7 行，3 人：Karma、Lux、Morgana | 原图 |
| Q02 | 1 行：P、Lux_P、Иллюминация | 推理图 |
| Q03 | 2 行：Karma W 与 Morgana P 都是 Self；该标注范围未查到 Ally 治疗 | 原图 |
| Q04 | 1 行：Morgana E，护盾未破时防控；显示条件与 Data Dragon 源地址 | 原图 |
| Q05 | 6 行，最高 340：Brand、Heimerdinger、Neeko、Velkoz、Xerath、Zyra | 原图 |
| Q06 | 10 行，Karma 的 5 个槽位共有 10 个已标注效果，逐行给出机制、目标和条件 | 原图 |
| Q07 | 6 行，Karma W 和 Morgana R；同一技能的自身效果与对敌机制配对 | 推理图 |
| Q08 | 4 类：Assassin 4、Fighter 2、Mage 1、Tank 1；类别可重叠 | 原图 |

## 4. 老师追问｜俄语可直接回答

**1. Что такое RDF-триплет и компетентностный вопрос? / 什么是 RDF 三元组和能力问题？**

**RU:** Триплет — это субъект, предикат и объект. Например: Люкс, hasAbility, Lux_Q. Компетентностный вопрос формулирует, что граф должен уметь отвечать; SPARQL делает этот вопрос проверяемым.

**中：** 三元组是主语、谓词、宾语，例如拉克丝、拥有技能、Lux_Q。能力问题先定义图谱应回答什么，再用 SPARQL 使其可检验。

**2. Что делают SELECT, WHERE и FILTER? / 三者有什么区别？**

**RU:** SELECT выбирает столбцы результата. WHERE задаёт шаблоны триплетов; одинаковая переменная связывает шаблоны. FILTER оставляет только строки, удовлетворяющие условию. В первом запросе он исключает совпадающие умения.

**中：** SELECT 选输出列，WHERE 匹配三元组模式，相同变量把不同模式连接起来，FILTER 按条件过滤。Q01 用它排除同一技能。

**3. Почему DISTINCT не оставляет одну строку на чемпиона? / 为什么没有只保留每人一行？**

**RU:** DISTINCT удаляет одинаковые строки по всем выбранным столбцам. Если отличаются умение или механика, строки остаются разными.

**中：** DISTINCT 对所有选出的列整体去重。技能或机制不同，仍是不同的行。

**4. RDFLib сам выполнил логический вывод? / RDFLib 自己推理吗？**

**RU:** В моём сценарии нет. HermiT выполняет логический вывод, а RDFLib читает исходный или уже материализованный граф и ищет совпадения. Для isAbilityOf можно также переписать запрос через исходное hasAbility, если не требуется демонстрировать обратное свойство.

**中：** 本项目不是。HermiT 负责推理，RDFLib 负责读原图或已物化的图并执行查询。若只要答案不展示逆关系，也可以用原图的 `hasAbility` 改写。

**5. Что делает hasSource/sourceURL в Q04? / Q04 的路径有什么用？**

**RU:** Это путь из двух свойств: от эффекта к узлу источника, затем от источника к его адресу. Поэтому можно показать не только ответ, но и откуда взялось утверждение.

**中：** 两段属性路径：从效果到来源节点，再从来源到 URL，因此能展示结论及证据出处。

**6. Зачем COUNT(DISTINCT ?champion) в Q08? / 为什么用 DISTINCT 计数？**

**RU:** Я считаю уникальных чемпионов внутри каждой категории. Один чемпион может быть в разных категориях, поэтому сумму по группам нельзя считать числом разных чемпионов.

**中：** 每组统计不同英雄；一名英雄可以属于多个类别，不能把各组相加当成不同英雄的总数。

**7. Что означает пустой результат? / 没查到就代表不存在吗？**

**RU:** Нет. В полной версии 173 чемпиона и 865 умений, но детальная разметка эффектов есть только для Кармы, Люкс и Морганы. Пустой ответ означает, что в данном графе нет подходящего известного факта.

**中：** 不是。全量图有 173 名英雄、865 个技能，但详细效果仅标注三位英雄。空结果只说明本图里没有符合条件的已知事实。

**8. Что делает run_queries.py? / 脚本怎么实现？**

**RU:** Он находит файлы по номеру, проверяет аргументы, выбирает один из двух графов и повторно использует уже загруженный граф. Затем Graph.query выполняет запрос, а скрипт печатает заголовки и строки. display_value сокращает только URI нашего пространства имён для читаемости.

**中：** 按编号找文件并检查参数，选原图或推理图，并复用已加载的图。`Graph.query` 执行查询，脚本打印列名和结果。`display_value` 把项目命名空间下的长 URI 简化为短名。

## 5. 转到 Embeddings 的一句话

**RU:** SPARQL отвечает по фактам, которые уже есть в графе или логически выведены. На следующем этапе я оцениваю, какие отсутствующие связи модель поставит выше в списке кандидатов.

**中：** SPARQL 查询已有或逻辑推导出的事实。下一阶段研究模型会把哪些尚未给出的候选关系排在前面。
