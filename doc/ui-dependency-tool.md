# UI 节点加载关系采集工具

工具位于 `ui_dependency_tool/`，独立运行，不导入 `ini_to_prefab`。只读扫描客户端 INI/Lua，不创建运行时组件。

## 使用

双击 `ui_dependency_tool/dist/UIDependencyTool.exe` 或 `ui_dependency_tool/start.cmd`。

1. 点击「选择单个 INI」只检测一个界面，或「选择目录」检测整个 `ui\Config\Default` 或其任意层级的子目录。目录模式也接受其所属的 `ui`、客户端目录或包含 `client/ui/Config/Default` 的工程目录。
2. 启动时自动载入累计扫描结果。选择新的目录或 INI 后，仍可查看已保存的结果。点击「开始扫描」会更新所选范围和本次重新分析的脚本，其他范围继续保留。搜索框支持 INI、分节、接口和表达式；回车或点击「筛选」。
3. 选中一行查看宿主、挂载路径、模板及证据。静态宿主待定位时，列表会在宿主栏显示带「AI 建议」标记的建议节点。详情在原始 JSON 前展示建议及其证据，或显示 AI 未能确定关系的原因。Ctrl+A 选中当前筛选结果。
4. 点击「按 INI 分析」，按路径搜索，使用 Ctrl 或 Shift 选择多个界面。切换搜索词时已选项会保留。工具提交所选界面已扫描的全部 Lua 动态加载和模板缓存，包含静态已解析的记录，共享的调用只提交一次。每批最多 5 条，完成一批就保存一批，可中途取消。
5. 需要分析个别记录时，在结果表格中选中一条或多条未解析记录，再点击「AI 分析选中项」。
6. 也可「导出 AI 任务包」：选中行时导出所选未解析项，没有选中行时导出当前筛选范围的未解析项。将任务包交给能读取本机源文件的 AI，完成后用「导入 AI 结果」导入 `response.json`。

「保存／导出结果」可另选输出目录；禁止把结果写入客户端 `ui` 源目录。「打开已有结果」可继续处理旧扫描。AI 分析和回填会校验所选记录的源文件，源文件变化时先重扫对应 INI 或目录。

单文件、子目录和整个 Default 扫描都以所选 INI 为入口。每份 INI 优先匹配同目录同名 Lua，缺少同名脚本时，查找同目录内含有该 INI 文件名或路径字面量的 Lua。随后沿语法树中的字面量 `require/dofile/loadfile` 追踪脚本依赖，共用脚本只检测一次。未关联的 Lua 只进入源码索引，供 AI 按需读取。实际检测文件数与索引数量分别记录在 `ini_files/lua_files`、`indexed_ini_files/indexed_lua_files`。

选择 `Default/ChatPanel` 等子目录时，遍历该目录及其后代的 INI。直接引用的 INI 子树中的嵌套 `RefPath/RefNode` 也会纳入检测。整个 Default 和同客户端 `ui/Script` 的索引可用于查找跨目录模板和脚本依赖。报告记录 `scan_mode=subdirectory` 和 `selected_directory`；打开旧结果、继续 AI 分析或再次检测时保留原子目录范围。

## 与 INI 转 Prefab 配合

扫描结果自动增加 `conversion-manifest.json`。在转换界面的「动态模板检测结果（可选）」中选择这份清单或完整的 `scan.json`。一键转换先在 Prefab 输出根目录下还原源 INI 相对 `ui/Config/Default` 的目录。有可导出的模板时，主预制和私有 Widget 放在其下的 INI 同名子目录。首次转换且没有模板时，主预制直接放在映射后的目录。

```text
<Prefab 输出根目录>/ActionBarBind/
  ActionBarBind.prefab
  WidgetCheckBox_Kungfu1.prefab
  WidgetCheckBox_State1.prefab
  WidgetHandle_TypeMode.prefab
```

每个 Widget 只导出目标分节及其后代，根节点名称与文件名相同，不附加 Panel 外壳。主预制继续使用现有转换规则。模板根的位置由实例控制；后代相对布局、组件和图片字体映射沿用原转换链路。只使用目标已有组件，不增加适配脚本或额外游戏运行时库。

### BaseClassWnd 公共控件

GUI 一键转换和 CLI `auto` 把 `Default/BaseClassWnd` 下的模板按来源 INI 和分节分别发布。例如，`ArenaAssistant_PromptEditor` 和 `ArenaAssistant_PromptList` 的 `Wnd_Search` 都引用 `SearchWnd.ini#Wnd_Search_Logs_J`。默认输出为 `Prefab/BaseClassWnd/SearchWnd/WidgetWnd_Search_Logs_J.prefab`，选择自定义 Prefab 输出根时，`BaseClassWnd` 随输出根移动。同一文件的 `Wnd_Search_Logs` 对应独立的 Widget。

- 首次直接转换公共 INI 时，选择包含引用方的 `conversion-manifest.json` 或 `scan.json`。工具反查清单里指向这个 INI 的模板，按分节去重。即使公共 INI 自己的模板列表为空，只要清单中包含上述两种引用，就会生成 `SearchWnd.prefab`、`WidgetWnd_Search_Logs.prefab` 和 `WidgetWnd_Search_Logs_J.prefab`。只扫描公共 INI 时，清单可能没有其他界面的引用。需要从空目录完整生成时，扫描范围应涵盖引用它的界面。
- 反查只收集目标分节。引用方的调用证据在 `widgets.json` 中标记为 `reverse_reference`，不会把引用方的私有模板或宿主标注写到公共界面。引用方快照过期时会重扫，AI 建议仍需显式勾选。未选清单时，工具仍会更新目录中已发布的公共分节。
- 主预制已手动移入同名子目录时，若原路径没有遗留预制及 META，且根节点的 `fileId` 与当前 INI 匹配，发布成功后会同步目录记录。对手动拆出并重新分配了 `fileId` 的 Widget，工具会核对标准路径、同目录主预制和对应分节的来源标识，再逐级比对节点名称、子节点顺序和组件类型。LuaBind 单独合并。只有单个节点或结构不匹配时，工具无法据此确认来源，会停止发布并保留现有文件。
- 明写的 `RefPath/RefNode` 首次转换即可识别，包括已到达的模板子树内的公共引用。Lua 加载沿用所选依赖清单。DX 宿主使用已有的「预制路径」和受支持的「INI 来源」。
- 转换宿主时创建缺少的公共控件。公共控件已存在时校验来源、结构和资源引用，直接复用现有文件、UUID 和人工编辑。选择「生成meta」且已有公共控件缺少 META 时，只补 META。
- 需要同步公共 INI 的修改时，**在一键转换中选中公共 INI 本身**，使用相同的 Prefab 输出根。工具原位更新这个 INI 已发布的分节，沿用已有 META 和 LuaBind 合并规则。转换宿主时若检测到公共 INI 相对上次发布有改动，会在报告里记录 `shared_widget_source_changed`。首次在另一台机器复用且缺少本地快照时记录 `shared_widget_snapshot_unknown`。
- 已有发布记录能确认来源的宿主私有路径会改指公共目录，旧副本保留。人工路径和来源不明的旧标注保留并报告。公共目标已被其他来源占用时，整批发布停止。
- 在 `widgets.json` 中查看公共控件的 `assetPath` 和 `action`。三种结果分别为首次创建 `created`、直接复用 `reused`、从公共 INI 更新 `refreshed`。
- 公共控件内部若加载某个宿主的私有 Widget，宿主报告以 `shared_widget_host_specific_load` 记录目标路径与调用位置。公共资产仅写入可跨宿主使用的路径。

### 私有 Widget 与宿主标注

以「源 INI + 模板分节」去重，多个调用和实例名共用同一个 Widget。发布时根据分节确定文件名，目标目录已有同名预制就原位更新并合并旧 LuaBind。同一包内不同模板或主预制需要同一文件名时，在 Widget 名称中加入源 INI 名，仍重名时追加序号。旧版曾因磁盘文件同名而分配过备用名时，如果标准名称的预制存在且该名称可供当前模板使用，重转会恢复使用标准名称。明确位于已引用子树中的嵌套模板也会继续导出。检测到的模板目标已知、但宿主仍未知时，可以导出模板资源，挂载疑问保留在清单和转换报告中。目录模式同名 Lua 作为界面候选关联。

在支持 **Node Load Prefab (EditorOnly)** 的 DX 工程中，转换器把生成的 Widget 路径填入实际加载它的节点。Inspector 的「预制路径」相对最终工程的 `assets` 目录。例如，`Default/ArenaVotingPanel.ini` 中的 `WndContainer_TeamList` 调用 `AppendContentFromIni` 加载 `WndContainer_Team`，使用默认输出目录时标注为 `Prefab/ArenaVotingPanel/WidgetWndContainer_Team.prefab`。DX 游戏导出器会剔除该编辑器组件，动态创建实例仍由界面的运行时逻辑负责。

同一节点重复加载同一 Widget 时填写一次。组件只能保存一条路径，同一宿主有多个模板或仍有未解析的目标时，在报告中保留候选和调用证据。单独的 `CreateItemData` 仅建立模板缓存，实际挂载看 `AppendItemFromData` 等加载调用。可在 `visualBindings.<节点>.nodeLoadPrefab` 核对标注结果。

一键转换会从最终输出位置已有的同名主预制或 Widget 继承「预制路径」，即使本次未选择动态模板检测结果。节点优先按稳定的 `fileId` 匹配，其次按相对根节点的完整层级路径匹配。旧值非空时原样保留，旧值为空时使用自动推断结果。节点无法唯一匹配时记录告警。旧值与自动推断值不同时，报告记录两者及采用的旧值。

### DX 的「INI 来源」与无清单重转

支持 `iniSource` 的 DX 版本会在同一宿主节点上填写「INI 来源」，格式为客户端相对路径加分节名。例如 `ArenaAssistant_PromptEditor.ini` 的 `Wnd_Search` 引用搜索框模板时，填写 `ui/Config/Default/BaseClassWnd/SearchWnd.ini#Wnd_Search_Logs_J`。首次转换从依赖清单中提取唯一的目标 INI 和分节，已有非空的人工标注优先。只有旧「预制路径」时，自动推导的路径与旧路径一致才补来源。旧版 DX 继续支持原有的「预制路径」。

再次运行 GUI 一键转换或 CLI `auto` 时，可以留空动态模板检测结果。工具在原位置更新带来源标注的主预制，并递归检查本次生成的 Widget 上已有的标注。

| 已匹配节点上的标注 | 重转结果 |
|---|---|
| 来源 INI 和分节存在，已填「预制路径」 | 私有 Widget 按相对 Creator `assets` 的标注路径创建或更新。公共控件按来源创建或复用，已确认的旧私有路径迁移，人工路径保留。 |
| 来源有效，「预制路径」为空 | 私有 Widget 在主预制目录分配文件名，公共控件使用 `BaseClassWnd` 下的公共路径，并把路径写回宿主。 |
| 来源格式有误、文件或分节缺失、预制路径越界 | 保留标注，在转换报告中记录原因，跳过该标注的生成。 |
| 多个宿主指向同一输出 | 相同来源共用一个 Widget。不同来源争用同一输出时，整批停止发布，错误列出冲突路径。 |

源 INI 位于当前客户端的 `ui/Config/Default` 内。主预制和所有 Widget 共用资源准备、引用校验与发布事务。在 `result.json` 的 `visualBindings.<节点>.nodeLoadPrefab` 可查看继承值和自动推导证据，在 `widgets.json` 可核对实际发布的源分节与目标路径。

已有的 `conversion-manifest.json` 可以继续使用。对于缺少宿主或未决加载详情的旧清单，转换器会从同目录、同批次且输入快照匹配的 `scan.json` 补充证据。旧清单有未决记录且无法恢复详情时，报告会提示重新扫描相关界面。

按清单或「INI 来源」原位更新私有 Widget 时，如果旧 LuaBind 节点在新结构中找不到唯一对应项，工具会保留该 Widget 和 META，继续转换主界面及其他模板。`widgets.json` 将该项记录为 `action=reused`，告警 `widget_lua_bind_unmatched` 包含文件路径和未匹配的节点。原文件仍参与最终校验。

AI 建议模板默认不参与转换，需显式勾选「包含已自行复核的 AI 模板建议」。主界面、Widget 和资源共用一次资源准备与发布事务。源快照变化、其他生成错误或最终校验失败都会停止整包发布。生成 META 时复用已有主预制及 Widget 的 UUID。重新转换时如果布局切换，已经确认归属的同源主预制及已有 META 会随发布迁移。新位置被占用时停止发布。已有 Widget 资产由工程继续管理。

转换报告目录的 `widgets.json` 保存模板源文件／分节到 Widget 文件名的对应关系、调用证据和未解析入口。这里导出可实例化资源供运行时加载。输出目录已经属于另一份同名 INI 时停止，避免覆盖其他界面包。已有的旧版带哈希 Widget 和对应表由已有项目管理，转换器只发布本次产物。

```powershell
python ui_dependency_tool/run.py scan G:/HD/sword3-products/client/ui/Config/Default/ActionBarBind.ini --out ui_dependency_tool/output/ActionBarBind
python -m ini_to_prefab.cli auto --ini G:/HD/sword3-products/client/ui/Config/Default/ActionBarBind.ini --dependency-report ui_dependency_tool/output/ActionBarBind/conversion-manifest.json
```

`--include-ai-widgets` 显式采用自行复核的 AI 模板建议。低层 `plan/run/convert` 仍针对单份预制；整包 Widget 导出使用 GUI 一键转换或 `cli auto`。

## AI 接入

采用「扫描核心 + 可选 AI 接入 + 外部任务包」三部分。扫描与导出不依赖 AI；内置入口适合批量重试、模型选择和回填；外部任务包适合在聊天中深挖复杂调用链。

参考 `AI_FIGMA_PREFAB/tools/prefab_preview_c++/gui_imgui/ai_session.cpp` 的 Codex app-server 流程，自动发现 `codex.exe`，通过 `initialize`、`model/list` 发现模型。沿用 CLI 当前提供方及登录，包括已通过 Seasun Token Hub 配置的 Codex；不复制或保存 Token，不切换账号，不修改 Codex 配置。

AI 分析用户选中的任务，通过 `read_source`、`search_source`、`ini_node` 查询本次索引中的源文件。源代码作为数据处理。分析进程禁用继承的 MCP 扩展和 shell 等能力，使用只读模式。模型不兼容或返回其他模型时明确报错，不自动换模型。需要本机 Codex 支持 app-server 的实验性 dynamicTools，协议不兼容时可使用外部任务包。

内置 AI 和导出的任务包都会收到已核对的 KGUI 接口说明，包括 `Station.Lookup`、窗口和 Item 的 `Lookup`、`GetParent/GetRoot`、`ExecuteWithThis`，以及模板缓存、实例命名和挂载规则。追查动态模板里的点击节点时，AI 会收到从事件发送节点追到模板实例化及所属帧的指引。具体宿主与模板须引用本次扫描索引内的 Lua 和 INI 证据。引擎实现位置见[源码入口](source-reference.md)。

目录扫描优先按有证据的宿主 INI 归组，宿主待定位时按 INI 对应的 Lua 及脚本依赖归组。单 INI 扫描下，该界面可分析本次扫描发现的全部 Lua 调用。旧报告可直接打开，旧版广扫产生的「归属待确认的脚本」记录随对应范围重扫更新。

AI 输出校验扫描 ID、任务 ID、INI／分节存在性、证据文件、准确调用行号及文件哈希。校验通过只表示这些事实成立，**不证明 AI 解释在语义上正确**。AI 结果单独保存为待复核建议，不覆盖静态状态和原始证据。换模型或重试会追加记录。内置分析要求整批任务集合完整后才回填。

## 静态分析范围与边界

- INI：`RefPath + RefNode`；分节与键名区分大小写，记录重复声明、缺失目标及行号。
- Lua：使用 Tree-sitter 语法树，排除注释、字符串中的伪调用。
- 直接加载：`AppendItemFromIni`、`InsertItemFromIni`、`AppendContentFromIni`、`AppendSubModuleFromIni`、`AppendTreeLeafFromIni`。
- 模板缓存：`CreateItemData` 来源和 `AppendItemFromData`；缓存入口单独归类，不当作最终实例挂载。
- 追踪常量、字符串拼接、别名、表字段、`ExportToLua` 及有证据的父节点／根节点。支持 `Wnd.OpenWindow`、`Station.OpenWindow`、`Station.Lookup`、`Wnd.LookupWindow`、`Station.SearchFrame` 和窗口／Item 的 `Lookup`、`Search`。双参数查找从指定窗口的根 Handle 查找 Item。跨 `RefPath/RefNode` 查找时保留实际挂载路径、节点定义文件和引用链证据。
- 展开可确定的短数字循环和常量表遍历。支持计算键、有限的模板分节候选和常见的 `string.format` 模板名。后缀仍不明确时，在目标 INI 中按已知前缀列出候选分节，保留原表达式供复核。Prefab 拆分使用已经确定的模板分节。
- 默认客户端静态扫描按移动串流关闭处理。直接调用全局 `IsMobileStreamingEnable()` 时取 `false`，因此可以沿 Lua 的 `and`／`or` 短路规则选出普通客户端分支。分析报告会记录这个假设。
- 对同文件可定位函数做有限调用上下文分析。依据 `module` 或与 `WndFrame` 名称匹配的脚本表为 `OnFrameCreate`、`OnFrameBreathe`、`OnFrameShow` 等帧回调绑定 `this`。从初始化回调追踪宿主变量、节点字段和模板缓存，并将有注册证据的事件传给 `OnEvent` 或指定回调。重名帧需要明确的打开证据。`ExecuteWithThis` 使用已定位的节点绑定回调对象，`GetRoot` 沿可确定的父链返回所属的 `WndFrame`。
- 模板分节与实例名分别保存；动态改名保留原表达式。动态节点保留模板来源和宿主路径，遇到 `ChangeRelation` 换父节点则转为待复核。
- 分页界面的 `GetActivePage()` 和 `GetActiveCheckBox()` 按 INI 中实际注册的页面与复选框配对。Lua 根据页名选择列表时，扫描器沿各页的分支追踪宿主、模板缓存和实例名。结果详情可查看每条关系的挂载路径。
- 支持 `GetWndOwner`、按名 `GetAncestor`，以及索引查找后回到已知父节点的写法。数字索引取到哪个 Item 取决于运行时顺序；只有父节点或根窗口可以确认时，直接挂到该 Item 的调用仍显示「未解析」。
- 支持通过 `:` 调用 Lua 表方法、简单的 `FormatString("Item<D0>", n)` 和已知整数转字符串。局部函数、闭包和有限分支一起分析，保留同一路径上的宿主与模板组合。
- 对已知帧，按控件类型和 Item 的 `EventID` 定位常见按钮、复选框、编辑框及 Item 回调的 `this`。支持全局 `RegisterEvent` 和按名称调用的 `ExecuteWithThis`。遇到节点自身覆盖事件、同名帧或关闭窗口时，按 KGUI 的回调和查找规则校验来源。
- 已知入口创建的模板实例，在该入口结束后仍有存活证据时，扫描器会按模板子树和 `EventID` 继续追踪 Item 回调。加载记录可包含模板创建、挂载、事件发送者及回调调用的证据。`this` 经参数传递或调用 `GetRoot()` 时沿实际挂载父链确认所属帧。遇到清空、删除、改名、换父、事件位修改或不明事件拦截时，受影响的发送者留待复核。运行时数据影响点击条件和实例数量时，已解析关系表示可证实的挂载路径。
- 帧或其引用子树绑定了 `WndClassName` 时，工具会查客户端 `ui/module_info.xml`、`ui/Script/class.lua` 和类定义。类没有实现该事件，或可确认处理器返回后仍会继续派发时，才沿这条路径进入帧的默认回调。结果会附上用于判断的源文件和行号。
- 已创建的动态 Item、缓存实例和窗口可按实例名再次 `Lookup`，并继续定位模板内部子节点；关系附上创建入口的证据。分支和独立入口分别保存状态，清空、删除、改名、换父、重名及未知名称加载会使受影响的查找证据失效。
- 支持有限 `ipairs` 循环累积控件绑定表，并将控件表、缓存和已知常量保存在节点字段中。迭代表本身或其别名可能被直接、间接修改时保留未知，不按原来的顺序猜测后续元素。
- 窗口查询保留窗口尚未打开的可能，沿 `if not frame`、`and/or` 和可确定的字符串条件分别分析。分支中的宿主、路径、模板和表字段一起保留，避免合并后错误配对。
- `OpenWindow` 的有限路径候选及第二个参数指定的运行时名称可用于定位脚本表。同名脚本表对应多个 INI 时，分别初始化和分析，避免后一份窗口覆盖前一份窗口的字段。

分析以静态证据为准。跨文件公共封装、无法绑定的回调、动态模块／路径、运行时数据、节点索引和换父关系仍可能需要复核。

`resolved` 表示已找到一个或多个有证据的加载关系，**不表示覆盖该调用的全部运行时上下文**。其他未确定上下文保留在 `other_contexts`。每个已识别调用点都有记录；语法错误文件中的记录统一保留为未解析，并产生告警。任意自定义动态调用形式不在覆盖保证内。

Lua 静态分析没有入口或窗口上下文的步数上限。分支较多的脚本可能需要较长时间，界面的「取消」在分析 Lua 时也可用。

同文件函数调用最多展开 12 层，每份脚本最多分析 8 个窗口上下文。优先覆盖直接加载函数和有发送节点证据的事件，再分析其余函数入口。有限分支最多保留 8 种组合，循环最多展开 16 种迭代组合。一个事件超过 16 个候选节点时，优先分析脚本中点名或绑定了处理函数的节点。告警记录超出限额的事件发送节点和窗口上下文数量。Lua 5.1 兼容转义按客户端规则读取，报告保留原始文本和行号。

## 输出

界面默认将同一客户端的累计报告保存在固定的 `ui_dependency_tool/output/` 目录，下次启动时直接读取其中的 `scan.json`。重新扫描子目录会清理该范围内已删除文件的旧记录。重新分析的调用仍有相同源证据时，会带入已有 AI 分析。首次升级可从固定的旧报告继续累积；固定文件尚未生成时，会读取最近一个可读取的旧日期目录报告。

- `scan.json`：完整快照、文件哈希、INI 入口及对应脚本、静态关系、字面量脚本依赖、其他上下文、AI 记录、告警。
- `conversion-manifest.json`：供转换器消费的分界面模板清单、稳定文件名、来源证据和源文件快照。
- `relations.csv`：Excel 可读的 UTF-8 BOM 静态关系表；同一入口多条关系分行保存。
- `unresolved.json`：未解析入口。
- `ai-reviews.json`：独立保存的 AI 分析与证据。
- `ai-response-*.json`：Codex 各批结构化结果，含实际模型；回填校验失败时也保留供检查。
- AI 任务包中的 `tasks.json`、`instructions.md`、`response.schema.json`、`response.example.json`：任务、上下文、说明及响应格式。

关系字段：`host_ini` 为宿主界面根的定义文件，`host_node` 为挂载节点的定义分节，`receiver_ini` 为该挂载节点自身的定义文件；挂载节点来自其他动态模板时二者可能不同。`host_path` 为可证明的挂载路径，`target_ini + target_node` 为模板，`instance_name` 为可解析的实例改名，原参数表达式始终保留。

`settings.json` 只保存源目录。读取模型或开始 AI 分析时自动查找本机 Codex CLI，忽略旧配置中的程序路径。输出、设置及构建中间文件不提交；发布 EXE 随工具提交。

## 源码与构建

源码启动需要 Python 3.11+；独立 EXE 无需 Python：

```powershell
python -m pip install -r ui_dependency_tool/requirements.txt
python ui_dependency_tool/run.py
python ui_dependency_tool/run.py scan G:/HD/sword3-products/client/ui/Config/Default --out ui_dependency_tool/output/hd
python ui_dependency_tool/run.py models
python ui_dependency_tool/run.py export-tasks ui_dependency_tool/output/hd/scan.json --out ui_dependency_tool/output/ai-tasks
python ui_dependency_tool/run.py import-ai ui_dependency_tool/output/hd/scan.json response.json --out ui_dependency_tool/output/hd
python -m pytest ui_dependency_tool/tests -q -p no:cacheprovider
```

已安装 PyInstaller 的 Windows Python 环境运行 `ui_dependency_tool/build.ps1`，发布到默认 `dist/UIDependencyTool.exe`。构建脚本只关闭实际可执行文件完整路径与该输出完全匹配的实例，随后使用默认目录构建。

`source.py` 负责文件索引与 INI 事实，`scanner.py` 负责 Lua 分析，`report.py` 负责结果／任务包／校验，`codex.py` 负责本机 AI，`gui.py`、`__main__.py` 提供界面及命令行。工具目录可以整体复制使用。

## 本次验证

- 13 项回归测试通过，涵盖别名、闭包变化／遮蔽、模板缓存、函数传参、注释／长字符串、插入接口参数、同名脚本误判、重设父节点、自引用 Lua 表、显式 self 调用、AI 校验及源文件变化。
- 使用新版 EXE 扫描 `G:/HD/sword3-products/client/ui/Config/Default`，以 1893 份 INI 为入口，在 1793 份已索引 Lua 中检测了 1395 份关联脚本，得到 2333 条加载、引用或缓存记录。用旧报告副本验证了全量重扫后归属待确认的记录数为 0。
- 本机 Codex 模型发现成功；通过一个隔离样例实际完成源文件工具读取、结构化分析及回填。
- 界面表格、筛选、多选、详情与模型选择已检查；独立 EXE 的扫描和 JSON／CSV 输出已验证。
- 1.1 增加单界面检测、字面量脚本依赖及嵌套声明引用；已用真实 `AddFriendPanel.ini`、`ActionBarBind.ini` 生成主预制与 Widget。回归覆盖去重、跨 INI 子树导出、AI 显式选择、源文件变化、META 保留和整包回滚。
- 1.2.0 使用发布 EXE 在同一 HD 客户端复扫。总计 2333 个调用点和声明中，已解析从 818 条增至 1428 条，未解析从 1515 条降至 905 条。按调用 ID 比对，有 621 条新解析、11 条转为待复核。工具专项测试覆盖生命周期、事件注册、引用挂载、循环、模板缓存和 Lua 5.1 转义。
- 1.3.0 使用发布 EXE 在同一批 1893 份 INI 和 1395 份关联 Lua 上复扫，2333 个入口的 ID 全部一致。181 条新增解析，4 条转为待复核，静态已解析由 1428 条增至 1605 条，未解析由 905 条降至 728 条。成就面板 Lua 的 38 个调用中，未解析由 13 条降至 8 条。第 3429 和 3431 行分别取用 `Handle_AchiShort` 和 `Handle_Achi`，能追踪到成就页与排行页各自的列表。新版所列的 472 项告警中，444 项说明控件事件的候选数超过枚举上限。
- 1.4.0 补充动态节点按名回查、窗口存在性与运行时别名、控件绑定表、字符串条件收窄，以及表字段跨分支的关联和失效处理。128 项工具专项测试及 69 项 Widget／Lua 布局集成测试通过。新增回归同时覆盖清空／重命名后的旧节点、间接修改迭代表、同表方法调用、循环表、提前返回和宿主／模板跨分支错配，防止为了减少未解析而产生错误关系。
- 1.4.0 发布 EXE 在同一批 1893 份 INI、1395 份关联 Lua 上全量复扫，源文件哈希与 2333 个入口 ID 均与 1.3.0 报告一致。新增解析 96 条，6 条退回未解析；已解析由 1605 增至 1695，未解析由 728 降至 638，净减少 90 条（约 12.4%）。本机本次扫描约 389 秒，未出现 Lua 分析异常。512 项告警包括 476 项事件发送节点枚举上限、27 项分析步数上限、8 项原始 INI 重复键和 1 项缺失字面量脚本依赖。
- 已知精度边界：商店脚本 16 个入口中已解析 10 个；成就面板 Lua 仍有 8 条未解析，主要涉及跨入口 `szMod` 状态及动态模板事件发送节点。本版退回的 6 条旧记录位于 `BattleFieldMap.lua`（756、758）、`CustomEffects.lua`（152、156）、`SelfiePosture.lua`（172）、`FriendTalkDisplay.lua`（1454），受分支／字段合并和入口预算影响；这不表示旧关系已被证伪。仍需保留实际上下文继续分析，不能只按相似节点名称或扩大入口预算强行认定。
- 1.4.1 使用发布 EXE 单独复扫 HD 的 `AchievementPanel.ini`。41 条记录中，已解析数从 33 增至 34。第 1534 行沿 `OnItemLButtonClick` 到 `ClickDLC` 的调用定位到 `Handle_A_Status`，加载模板为 `Handle_My`。回归覆盖旧步数上限后的点击分支和 Lua 分析中的取消。
- 1.4.2 重新打开实际保存的成就面板报告，可按 `WndContainer_ListTotal` 搜到第 1573 行。列表与详情展示已保存的 AI 建议，包含 `Btn_ActMode` 的挂载路径及动态模板点击来源的证据。
