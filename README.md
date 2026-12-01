# 榆湾口述史展导听服务

榆湾社区口述史展的编辑从访谈采编接收声音和停顿，发行原稿或精简稿。领播员用冻结稿开场，现场一拍一拍提交观众听到的内容。次日场务按结案号核对每个实播拍及其稿内出处。

## 运行

环境为 Python 3.11，仅用标准库。以下命令从项目根目录运行。

```text
python3 -B check_project.py
python3 -B exhibit.py demo
```

第一条使用控制台提供的回归入口，执行 `tests` 包的完整 `unittest` 套件。直接发现同一套测试可运行 `python3 -B -m unittest discover -s tests -t .`。回归在独立临时目录启动两个本机进程，使用动态端口。演示用独立临时库和本机 HTTP 入口，装载样例、领取会话、断开编排端、共播、选稿、重开现场、收场并按原号查档。样例 T 依次实播 `AAAA`、`BBBB`、`CCCC` 和停顿。

在两个终端运行自己的服务时使用不同数据库。

```text
python3 -B exhibit.py load-samples --db authoring.db
python3 -B exhibit.py serve-authoring --db authoring.db --port 8001
python3 -B exhibit.py serve-site --db site.db --port 8002
```

只使用自己的业务输入时可以跳过样例装载。两种服务启动时建立缺少的表。也可分别运行 `python3 -B exhibit.py init authoring --db authoring.db` 和 `python3 -B exhibit.py init site --db site.db`。重跑初始化保留已有资料。重复装载样例保留样例身份、已经冻结的材料、用户编辑过的工作稿和节目。首次装载中断时再次装载会补发尚未冻结的样例稿。服务只绑定 `127.0.0.1`。端口 0 由系统分配端口，启动首行 JSON 给出绑定结果。接口供本机值班流程使用，领取完整交付时由值班调用者选择可信的编排来源。

## 编稿与开场

每个声音拍是 4 字节的固定载荷。在 JSON 中用 `{"kind":"sound","payload":"QUFBQQ=="}` 表示。停顿用 `{"kind":"pause"}` 表示并占一拍。载荷是供本地导听接口交付的固定声音数据。样例用 `AAAA` 等标识代表声音，不进行设备解码。实播以现场成功提交声音或停顿并生成序号为准。段名用于定位，显示文字用于编稿，类别和完整字节值用于可闻比较。

下表所有请求体均为 JSON 对象。路径中的标识使用 URL 百分号编码，例如含空格时编码为空格对应的转义。正文中的阵列保持给定次序。

| 编排入口 | 输入 | 成功响应 |
| --- | --- | --- |
| `POST /assets` | 声音或停顿对象 | 201，原值及 `asset_id` |
| `GET /assets/{asset_id}` | 素材号 | 200，原登记值 |
| `POST /drafts` | `title`、`sections` | 201，工作稿和 `draft_id` |
| `PUT /drafts/{draft_id}` | `title`、`sections` | 200，已保存工作稿 |
| `GET /drafts/{draft_id}` | 工作稿号 | 200，工作稿 |
| `POST /revisions` | `script_id` | 201，带 `based_on` 的独立工作稿 |
| `POST /freeze` | `draft_id` | 201，`script_id`、原工作稿快照和有序 `catalog` |
| `GET /scripts` | 无 | 200，`script_ids` |
| `GET /scripts/{script_id}` | 冻结稿号 | 200，冻结快照 |
| `POST /programs` | `program_id`、`title`、`script_ids` | 200，已保存节目 |
| `GET /programs/{program_id}` | 节目号 | 200，当前节目 |
| `POST /open` | `program_id`，可选 `script_ids` | 201，`session_id`、节目号和本次冻结稿清单 |
| `GET /packages` | 无 | 200，已发行 `session_ids` |
| `GET /packages/{session_id}` | 会话号 | 200，本次固定交付 |

每个段对象有 `section_id`、`label` 和按播放顺序提供的 `asset_ids`。例如 `{"section_id":"引导","label":"请看左侧","asset_ids":["sample-a","sample-b"]}`。段内从 1 编号，重复素材分别计拍，空段和空稿贡献零拍。重复段标识或缺少任一素材都会拒绝整稿冻结。勘误从冻结原文复制段和引用，后续编辑得到新稿号。旧版的逐拍目录保留原值。

节目保存一份或两份候选稿号。开场优先采用请求中指定的稿号，省略时采用节目保存的顺序。开场核对每个冻结稿及素材，工作稿号即使已有同源冻结稿也不具开场资格。开场与领取分开。先向编排端开场，再领取 `GET /packages/{session_id}` 的完整对象。节目编辑只影响后续开场。

## 现场推进与查档

| 现场入口 | 输入 | 成功响应 |
| --- | --- | --- |
| `POST /intake` | 编排端原交付对象 | 200，当前现场快照 |
| `POST /advance` | `session_id` | 200，`status`、`played_count`、可空的 `beat` |
| `POST /choose` | `session_id`、`script_id` | 200，选稿提交时的现场快照 |
| `GET /heard/{session_id}` | 会话号 | 200，现场快照 |
| `POST /close` | `session_id` | 200，固定结案 |
| `GET /lookup/{record_id}` | 结案号 | 200，原存结案 |

交付含 `version`、`session_id`、`program_id` 和有序 `tracks`。每轨有 `script_id` 和逐拍 `beats`。拍记录包括段、段内拍号和可闻值。现场领取后使用自己的副本。有效交付重投返回当前快照。同号不同交付返回 `package_conflict`。领取后可停掉编排服务，再推进和选稿。

`played` 表示实际提交一拍。`waiting_for_choice` 表示待选且本次未提交。`finished` 表示已确定的稿已播尽且本次未提交。单稿领取即确定。双稿下一拍均存在且可闻值相等时提交共同拍，否则待选。两稿同时播尽也可以选稿。选稿和推进在同一现场库按提交串行，选稿生效时以当时已经提交的流水长度为准。现场快照包含 `selected_script`、`expected_count`、`played_count`、`complete`、`beats`，以及会话、节目和候选稿身份。待选时 `selected_script`、`expected_count` 和各拍 `origin` 为空。选定后 `origin` 含 `script_id`、`section_id`、`beat`。每个实播拍保留 `sequence` 和 `audio`。

选稿并播尽后才可收场。结案保存 `record_id`、`session_id`、`program_id`、`selected_script` 和按实际序号排列的 `beats`。同场再次收场仍领取原案。改稿和重开均可按旧结案号取原资料。

错误响应为 `{"error":"错误码","detail":"说明"}`。400 表示结构、素材规格、备选稿数量或交付格式无效。404 表示请求对象或入口不存在。422 用于段重号、冻结缺素材、开场材料不可用、稿号未冻结或待选时指定场外稿号。409 用于交付冲突、检查期间工作稿变化、单稿选稿请求、重复选稿或提前收场。提前收场使用 `choice_required` 或 `playback_incomplete`。查询保持状态，失败的开场、领取、选稿与收场不产生成功记录。

## 回归覆盖

`tests/test_preparation.py` 核对段序、重复引用、勘误隔离、重复初始化和样例保留、坏素材、重复段、原子冻结、冻结开场资格及固定交付。`tests/test_live.py` 核对停顿、同声异素材、同字异停顿、异分段续播、两种交接顺序、请求重叠、离线重开与重复领取。`tests/test_closing.py` 核对收场资格、两稿播尽后的选稿、空稿以及重开后按旧号读回结案。测试中的预期按给定段序及现场提交边界独立列出。
