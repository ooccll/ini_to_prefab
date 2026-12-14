# 批量重新转换已有 Prefab

双击工具目录的 `start_batch_gui.cmd`，或在该目录运行 `python -m ini_to_prefab.batch_gui`。单个界面首次发布和目录迁移仍使用 `start_gui.cmd`。

1. 选择客户端的 `ui/Config/Default` 作为源 INI 根目录，选择 Creator 工程 `assets` 下的 Prefab 输出根目录。首次打开会从单文件工具上次选择的 INI 推导源目录，并沿用其输出路径和模板清单。之后独立保存到 `state/batch-settings.json`。
2. 点击「扫描匹配」。扫描只读取目录和已有发布记录。切换任一匹配根目录后需重新扫描。
3. 匹配成功的行默认全选，点击选择列或按空格可切换，也可全选或全不选。核对图集目录和动态模板检测结果。若使用模板清单，请选覆盖本批界面的检测结果。只有自行复核过的 AI 建议才应勾选。
4. 点击「开始批量转换」。工具按列表顺序逐个发布。点击「停止转换」会等当前界面处理完再停止，已成功的界面保留。单项失败后继续下一项。修正问题后可点击「仅重试失败项」重试本次扫描中尚未成功的失败项。
5. 点击「打开报告目录」查看 `reports/batch_*/result.json`。每个批次单独记录匹配、未选、跳过、成功、失败或停止未执行的条目、原因、耗时和单项报告路径。告警、资源引用与模板明细见单项报告。

## 匹配和写入范围

| 已有 Prefab 相对路径 | 源目录下的候选 INI |
| --- | --- |
| `LoginPassword.prefab` | `LoginPassword.ini` |
| `BaseClassWnd/SearchWnd.prefab` | `BaseClassWnd/SearchWnd.ini` |
| `LoginRoleList/LoginRoleList.prefab` | `LoginRoleList/LoginRoleList.ini` 或 `LoginRoleList.ini` |

递归枚举已有的 `.prefab`，忽略 `.meta` 和子目录链接。只按相对路径及同名分组目录查找。多个来源或同一个 INI 对应两份预制时，通过发布记录确认归属，仍不明确就跳过。未匹配的文件不会作为独立任务转换，也不会遍历源目录补建主界面。

批量刷新会覆盖勾选的主预制。沿用单文件工具的原层级、UUID、LuaBind 合并、资源检查和单界面发布回滚规则。「生成meta」默认关闭。手工调整的布局等属性可能被 INI 的转换结果覆盖。没有独立 INI 的 Widget 不单独排队，关联模板、公共控件、图集和资源可能随主界面更新或生成。过期的检测结果会按单文件规则重新扫描。

原位更新私有 Widget 时，若 LuaBind 绑定的旧节点无法唯一匹配，工具沿用该 Widget 和原 META，继续刷新主预制和其他模板。校验与发布通过后，该行显示「成功」及沿用的 Widget 数量，不进入「仅重试失败项」。批量报告的 `retainedWidgets` 列出原文件路径，单项报告中的 `widget_lua_bind_unmatched` 记录具体原因。

若转换算出的主预制路径与扫描路径不同，或需要迁移旧预制，本项停止发布并记录失败。请检查模板清单及目录，确实要迁移时使用单文件工具处理，再重新扫描。
