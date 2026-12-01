# 导听休息单

普通导听的术语、已提供入口与运行命令见 README.md。实播拍数包括声音和原稿中的停顿。休息是暂时停止推进，现场恢复后仍沿原拍序播放。

## 开场许可

编排端接受 `POST /open` 的可选字段 `break_sections`。字段是以本次开场的两个冻结稿号为键的 JSON 对象，值是各稿获准使用的段号数组。允许某稿数组为空。以下的 `wharf`、`S`、`T` 应替换为已登记的节目号和冻结稿号。

```json
{"program_id":"wharf","break_sections":{"S":["intro"],"T":["intro"]}}
```

获准位置是本稿该段最后一拍之后的边界。段必须属于指定的冻结稿、至少有一拍，且段尾之后还有本稿的拍。字段格式错误返回 400。许可给错开场稿、用于单稿场或引用不合格段尾返回 409，这次开场不发行交付。相同段号在不同稿内分别认定。省略 `break_sections` 时照常开场。

`GET /packages/{session_id}` 领到的完整交付携带本次冻结许可，原样递送到现场的 `/intake`。按原号重领仍是本次交付，重投原交付保留已办休息单和实播进度。旧交付照常接收。

## 现场办理

`POST /breaks` 申请一次休息。`session_id` 为已领会话号，`break_id` 为现场内唯一的休息单号。`inclusive_from` 和 `inclusive_to` 是含两端的正整数窗口。起点须大于首次申请时的实播拍数。倒置窗口属于格式错误。若仍可选的某稿在窗内无获准点，返回 409，不占用休息单号。

```json
{"session_id":"session-example","break_id":"rest","inclusive_from":2,"inclusive_to":3}
```

`GET /breaks/{break_id}` 查当前状态，`POST /breaks/{break_id}/resume` 恢复。恢复的请求体为 `{"session_id":"session-example"}`，只能办理同场已经暂停的单。恢复请求成功后由 `/advance` 播放下一原拍。成功办理的申请和恢复可同参复领原 HTTP 状态码和响应正文。查单读取当前结果。

三种响应均含 `session_id`、`break_id`、`inclusive_from`、`inclusive_to`、`policy`、`points_by_script`、`pause_after` 和 `state`。`policy` 在全馆统一为 `fixed`（确点）或 `per_script`（分稿）。`points_by_script` 按申请受理时仍可选的稿列出窗内获准点，点按拍数升序。确切停点尚未确认时 `pause_after` 为 null。

- 确点单无共同点且尚未选稿，申请返回 202，`state` 为 `awaiting_choice`。选稿后确认本稿最早获准点。已有共同点的确点单固定最早共同点，后续选稿沿用这个确认点。
- 其他受理申请返回 201，`state` 为 `confirmed`。分稿单以本稿最早获准点兑现。两稿最早点相同时可确认为同一停点。申请时已选稿的单直接确认本稿最早获准点。
- 已有确认点时，在该点的下一次 `/advance` 返回 HTTP 200，`status` 为 `paused`、`played_count` 为停点、`beat` 为 null。休息单状态为 `paused`。待选单或停点尚未确认的分稿单，则须保住各稿最早获准点。下一拍会跨过仍须保住的最早停点时，推进返回 HTTP 200，`status` 为 `waiting_for_break_choice`，`played_count` 保持原值，`beat` 为 null。其余位置保留原共播和选稿语义。
- 恢复返回 200，`state` 为 `resumed`。查询返回 200。业务冲突或不具办理资格返回 409，未知会话或单号返回 404，字段格式错误返回 400。

## 请求演练

两个稿的原声顺序均是 `A B C D`，S 分段为 `[AB][CD]`，T 分段为 `[ABC][D]`。仅准在各自第一段后停。现场听完 A 申请 `[2,3]`，听完 B 后须先选稿。选 S 时暂停在 2，选 T 时须先播 C，在 3 暂停。恢复后其余原拍各播一次，签存保留各自稿内出处。

较晚共同点的示例为 S `[AB][CD][E]`、T `[ABC][D][E]`，各稿均允许在前两段的段尾休息。听完 A 后申请 `[2,4]`。确点单可继续播到 4。分稿单在 B 后须先选稿，选 S 就在 2 停。

`python3 -B breaks_fixture.py` 使用原 HTTP 接口演示未开休息许可的对照场。实现休息单后，`python3 -B breaks_fixture.py --feature` 可跑上述联动场景，含现场重开和原响应复领。
