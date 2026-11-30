# UI 节点加载关系采集工具

工具位于 `ui_dependency_tool/`，独立运行，不导入 `ini_to_prefab`。只读扫描客户端 INI/Lua，不创建运行时组件。

## 使用

双击 `ui_dependency_tool/dist/UIDependencyTool.exe` 或 `ui_dependency_tool/start.cmd`。

1. 选择 `ui\Config\Default`。也接受其所属的 `ui`、客户端目录或包含 `client/ui/Config/Default` 的工程目录。扫描仅覆盖该 `Default` 的 INI/Lua 和同客户端 `ui/Script` 的 Lua。
2. 点击「开始扫描」。完成后自动保存结果，搜索框支持 INI、分节、接口和表达式；回车或点击「筛选」。可按未解析、AI 待复核、INI 声明引用、模板缓存筛选。
3. 选中一行查看原始调用、变量表达式、宿主／模板关系、未解析原因、证据行号。Ctrl+A 选中当前筛选结果。
4. 需要 AI 时，先「读取可用模型」，选择模型和该模型支持的推理强度，再选中未解析项，点击「AI 分析选中项」。每批最多 5 条，逐批保存；可取消，已完成批次保留。
5. 也可「导出 AI 任务包」：选中行时导出所选未解析项，没有选中行时导出当前筛选范围的未解析项。将任务包交给能读取本机源文件的 AI，完成后用「导入 AI 结果」导入 `response.json`。

「保存／导出结果」可另选输出目录；禁止把结果写入客户端 `ui` 源目录。「打开已有结果」可继续处理旧扫描；AI 分析或导入前会校验文件清单及哈希，变化后需重新扫描。

## AI 接入

采用「扫描核心 + 可选 AI 接入 + 外部任务包」三部分。扫描与导出不依赖 AI；内置入口适合批量重试、模型选择和回填；外部任务包适合在聊天中深挖复杂调用链。

参考 `AI_FIGMA_PREFAB/tools/prefab_preview_c++/gui_imgui/ai_session.cpp` 的 Codex app-server 流程，自动发现 `codex.exe`，通过 `initialize`、`model/list` 发现模型。沿用 CLI 当前提供方及登录，包括已通过 Seasun Token Hub 配置的 Codex；不复制或保存 Token，不切换账号，不修改 Codex 配置。

AI 分析用户选中的任务，通过 `read_source`、`search_source`、`ini_node` 查询本次索引中的源文件。源代码作为数据处理。分析进程禁用继承的 MCP 扩展和 shell 等能力，使用只读模式。模型不兼容或返回其他模型时明确报错，不自动换模型。需要本机 Codex 支持 app-server 的实验性 dynamicTools，协议不兼容时可使用外部任务包。

AI 输出校验扫描 ID、任务 ID、INI／分节存在性、证据文件、准确调用行号及文件哈希。校验通过只表示这些事实成立，**不证明 AI 解释在语义上正确**。AI 结果单独保存为待复核建议，不覆盖静态状态和原始证据。换模型或重试会追加记录。内置分析要求整批任务集合完整后才回填。

## 静态分析范围与边界

- INI：`RefPath + RefNode`；分节与键名区分大小写，记录重复声明、缺失目标及行号。
- Lua：使用 Tree-sitter 语法树，排除注释、字符串中的伪调用。
- 直接加载：`AppendItemFromIni`、`InsertItemFromIni`、`AppendContentFromIni`、`AppendSubModuleFromIni`、`AppendTreeLeafFromIni`。
- 模板缓存：`CreateItemData` 来源和 `AppendItemFromData`；缓存入口单独归类，不当作最终实例挂载。
- 追踪常量、字符串拼接、别名、直接表字段、`Station.Lookup`、`Lookup`、`ExportToLua` 及有证据的父节点／根节点。
- 对同文件可定位函数做有限调用上下文分析。仅通过明确 `module` 和 `OnFrameCreate` 绑定生命周期根，不凭同名 Lua 推断宿主。
- 模板分节与实例名分别保存；动态改名保留原表达式。动态节点保留模板来源和宿主路径，遇到 `ChangeRelation` 换父节点则转为待复核。

不执行 Lua，不推断运行时触发条件或实例数量。跨文件公共封装、匿名回调中的调用链、动态模块／路径、循环值集合、复杂闭包／别名、运行时节点移动仍可能无法解析。不会仅因模板名明确就认定宿主已知。

`resolved` 表示已找到一个或多个有证据的加载关系，**不表示覆盖该调用的全部运行时上下文**。其他未确定上下文保留在 `other_contexts`。每个已识别调用点都有记录；语法错误文件中的记录统一保留为未解析，并产生告警。任意自定义动态调用形式不在覆盖保证内。

函数调用展开深度最多 5，单文件解释步数最多 80000，达到上限明确告警。未能读取的文件不会当作已成功扫描。结果记录扫描范围、边界及告警。

## 输出

默认保存在 `ui_dependency_tool/output/年月日-时分秒/`：

- `scan.json`：完整快照、文件哈希、入口、静态关系、其他上下文、AI 记录、告警。
- `relations.csv`：Excel 可读的 UTF-8 BOM 静态关系表；同一入口多条关系分行保存。
- `unresolved.json`：未解析入口。
- `ai-reviews.json`：独立保存的 AI 分析与证据。
- `ai-response-*.json`：Codex 各批结构化结果，含实际模型；回填校验失败时也保留供检查。
- AI 任务包中的 `tasks.json`、`instructions.md`、`response.schema.json`、`response.example.json`：任务、上下文、说明及响应格式。

关系字段：`host_ini` 为宿主界面根的定义文件，`host_node` 为挂载节点的定义分节，`receiver_ini` 为该挂载节点自身的定义文件；挂载节点来自其他动态模板时二者可能不同。`host_path` 为可证明的挂载路径，`target_ini + target_node` 为模板，`instance_name` 为可解析的实例改名，原参数表达式始终保留。

`settings.json` 只保存源目录和 Codex 路径。输出、设置及构建中间文件不提交；发布 EXE 随工具提交。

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
- 对 `G:/HD/sword3-products/client/ui/Config/Default` 及 `ui/Script` 完成全量扫描，索引 1893 个 INI、1793 个 Lua，保留 2489 个加载／引用／缓存入口；输出中包含重复键、语法错误及分析上限告警。
- 本机 Codex 模型发现成功；通过一个隔离样例实际完成源文件工具读取、结构化分析及回填。
- 界面表格、筛选、多选、详情与模型选择已检查；独立 EXE 的扫描和 JSON／CSV 输出已验证。
