# 端游 INI 到 Cocos Prefab

工具使用端游实际 INI、Lua、字体和图集；不套用来源项目的手游外壳规范。运行所需的 INI、Prefab 和图集工具随 `ini_to_prefab/runtime/` 一起分发。原 INI 不修改。一键模式先在工具目录暂存和校验，再更新最终目录中的相关资源并保留 UUID；分阶段 create 仍拒绝覆盖。

## 一键转换（推荐入口）

双击 `start_gui.cmd`，运行 `python -m ini_to_prefab`，或直接运行完整项目中的 `ini_to_prefab/gui.py` 打开图形界面。选择 INI 后点击“一键转换”。

首次启动默认目录：

- Prefab：`G:/HD/sword3-products/tools/CocosCreator/project/assets/Prefab/dx`
- 图集：`G:/HD/sword3-products/client/mui/UIAtlas2/dx`
- 字体：由 Prefab 所属 Creator 工程的 `assets/Fonts` 确定，复用已有字体与 UUID。

一键发布遇到源字体文件名为 `fzht_GBK.TTF`（大小写不敏感）时，直接绑定现有的 `tools/CocosCreator/project/assets/Fonts/Base/fzht_GBK.TTF` 及其 `.meta` UUID。该字体只在临时转换包中复制用于渲染校验，不会再次发布到最终工程；字体文件、`.meta` 或 UUID 缺失/无效时会直接终止转换。其它字体和独立 `--out-root` 结果包沿用原有复制与 UUID 复用逻辑。

Prefab 直接写到 `<Prefab 输出目录>/<界面名>.prefab`。图集保留原有相对目录，输出 PNG、PLIST、JSON、KTX 及配套 meta。Creator 的 `assets/UIAtlas2/dx` 必须指向选定的图集目录；当前 HD 工程已有目录链接，工具不改动链接。GUI 路径和保留层级选项保存在工具根目录 `gui-settings.json`，下次启动自动恢复；配置损坏会提示并使用默认值。

命令行使用同样的最终目录模式：

```powershell
python -m ini_to_prefab --ini 'G:/HD/sword3-products/client/ui/Config/Default/Screen.ini'
python -m ini_to_prefab.cli auto --ini '<source.ini>' --prefab-root '<project>/assets/Prefab/dx' --atlas-output-root '<atlas-directory>'
```

自动执行工具检查、INI/Lua 审计、隐藏页布局补查、字面量 Lua 依赖查找、字体与图集准备、结构简化决策、计划预检、Prefab 生成、引用检查及默认状态的 content 渲染比较。`--lua` 可重复添加业务脚本；`--preserve-hierarchy` 禁用结构删除；`--canvas W H` 指定预览画布。

**更新与清理：** 同名文件自动更新，保留已有 Prefab、字体、图集及已有帧的 UUID；相同内容不写回。图集源文件、打包工具和输出指纹记录在工具目录 `state/atlases/`，源或工具改变时重新打包；已有共享帧和切片必须能可靠匹配，否则停止发布。候选先完成校验，再备份并发布；目标被外部修改时停止，普通发布/最终校验失败时回滚。事务记录在 `state/publications/`，中断任务会阻止重叠发布，需依据保留的日志和备份处理，不能直接删除锁绕过恢复。

**图集缓存分层：** 缓存版本 2 分别记录 PNG、PLIST、游戏 JSON、KTX 的 `packedFiles` 指纹，以及四类 `.meta` 的 `metadataFiles` 指纹。源、打包工具、选项和四个资源文件未变时，Creator 改写 `.meta` 不再触发逐帧提取、TexturePacker 或 ASTC 编码。元数据指纹未变时继续复用；改写后从已校验的 PLIST 重建帧几何，在暂存副本保留当前 UUID、帧名、普通帧九宫边距，并按原规则恢复所用及共享切片。缺少元数据、UUID 无效或帧匹配不确定时停止，不能通过重打包绕过身份检查。旧版完整文件指纹缓存仍可读取，版本升级随资源发布事务一起提交，失败一并回滚。转换报告中的 `resourceCache` 给出资源复用、元数据刷新和重建组数。

本机 `CharacterPanel` 元数据改写对照（45 组图集，复制资源后仅改写四类元数据，前后各一次）：资源准备从 85.9 秒降至 8.7 秒，减少约 90%；TexturePacker 和 ASTC 调用均从 45 次降至 0 次，逐帧提取从 3404 次降至 0 次。两次共 364 个资源文件（含 Prefab、字体和元数据）及三张对照 PNG 字节完全一致。该对照复用了同一份只读源审计，未发布正式资源；元数据未改写的完整转换也通过，原有缓存命中场景不重复重建元数据。

临时数据位于工具根目录 `temp/<任务ID>/`。原生工具通过临时 ASCII 盘符访问中文目录，实际数据仍在本任务目录中；无法建立映射时直接报告错误。成功保存 `reports/<任务ID>/result.json`、简化/保留原因、决策和运行时摘要，然后清理本次临时数据；失败保留现场。清理失败单独提示，不清理历史任务，也不沿目录链接删除其他资源。GUI 提供打开 Prefab 和报告目录的按钮。

**自动精简边界：** 工具逐项检查结构、变换、显隐、组件和引用；发现关联 Lua 而无法证明间接绑定安全时保留节点并说明原因，不调用模型、不伪造 `luaReviewed=true`。动态 Lookup、Lua 移植和引擎交互验收仍需人工处理。静态成功的 `needs_review` 不等于运行时通过；默认状态截图不证明所有分页均已像素验收。

兼容原独立结果包模式：显式传入 `--out-root <尚不存在的目录>`，保留完整中间报告与对照图，不发布最终目录。该参数不能与 `--prefab-root` / `--atlas-output-root` 同用；此模式的 `--atlas-root`、`--imported-font-root` 指定复用来源。

运行环境：Python 3.12+、Pillow、NumPy，完整项目内的 EXE 和工具清单，以及客户端关联 Creator 工程的 TexturePacker/ASTC 编码器。单独复制 gui.py 或 Python 包不能代替完整分发。

## 分阶段执行

从本项目根目录执行：

```powershell
python -m ini_to_prefab.cli check-tools
python -m ini_to_prefab.cli audit --ini '<client>/ui/Config/Default/Screen.ini' --probe-hidden-layout --out '<run>/audit.json'
python -m ini_to_prefab.cli prepare-visual --audit '<run>/audit.json' --client-root '<client>' --atlas-root '<existing-atlas>' --assets-root '<run>/project/assets' --imported-font-root '<imported-fonts>' --out '<run>/visual-assets.json'
python -m ini_to_prefab.cli plan --audit '<run>/audit.json' --client-root '<client>' --visual-assets '<run>/visual-assets.json' --identity-namespace '<project>' --decisions '<run>/decisions.json' --out '<run>/plan.json'
python -m ini_to_prefab.cli run --plan '<run>/plan.json' --prefab '<run>/project/assets/Prefab/Screen.prefab' --report '<run>/result.json' --dry-run
```

检查计划后去掉 --dry-run 生成候选。没有结构简化时省略 --decisions。--imported-font-root 可选；仅在源字体字节完全一致时复用该目录中的既有 UUID，否则按源字体身份暂存导入。资源准备是明确的写入步骤；audit 与 plan 保持只读，报告写入调用方指定位置。

**中间报告存储：** `audit.json` 的 `layout`、`plan.json` 和生成报告的 `layoutContract` 使用共享文件引用，包含 `format: gzip-json-v1`、相对路径及压缩文件 SHA-256。完整布局证据保存为同目录的 `layout-<sha256>.json.gz`，使用紧凑 UTF-8 JSON 和 gzip 一级压缩，按快照分块编码；一键任务内只编码一次。小报告仍使用缩进 JSON，资源 JSON、Creator `.meta` 和发布日志格式不变。

移动或复制报告时，一起携带引用的 `.json.gz` 文件；分阶段命令把报告写到其他目录时会自动复制共享文件。现有 CLI 自动读取新版引用和旧版内嵌布局报告；缺少文件、压缩损坏、格式不支持或哈希不符时停止并报错。Python 调用 `from ini_to_prefab.report_io import read_report`，再用 `read_report(Path('plan.json'))` 获取与旧版一致的完整字典。`write_report` 保存新版格式；用同一个 `ReportStore` 复用布局时，注册后的布局应保持只读。`run`、`convert` 的终端输出为状态、告警、阶段和报告路径摘要，完整结果从报告读取；`--dry-run` 仅输出摘要，不创建报告或压缩文件。成功发布的临时清理、失败现场和独立结果包的保留规则不变。

本机 `CharacterPanel` 对照（953 个源节点、279 份布局快照，优化前后各一次）：三份报告及共享文件从 2.26 GB 降至 23.9 MB；报告保存耗时从 49.5 秒降至 2.49 秒，减少约 95%；转换至渲染校验从 211.6 秒降至 168.8 秒，减少约 20%。两次使用相同的正式资源作为只读复用来源，结果写入独立临时目录，不发布正式资源；完整布局数据、其余报告字段（归一化任务路径后）、Prefab 和三张对照 PNG 均一致。该结果是本机单轮测量，其他界面和机器的收益取决于报告体积和磁盘速度。

布局使用源工具的 final stableRect，隐藏分支和分页补查保留独立状态快照；未得到最终矩形的节点单独记录，不用预排冒充最终布局。文本、字体、描边、阴影、按钮状态组、九宫边距和单图按源事实映射。动态约束保存为 layoutContract，未完成的运行时行为仍标记 needs_review。

**布局与交互适配：** WndContainer 自动布局生成 `cc.Layout`；Handle 1–5 使用随包生成的 `LegacyHandleLayout`，并禁用同节点的原生 Layout，避免两个组件争抢位置。显式滚动 content 布局仍优先使用用户选择的原生 Layout，并记录 `layout_explicit_override`；自动简化保留布局参与节点，避免改变排版单位。固定尺寸不会阻止 Layout 重排位置。生成报告及一键结果中的 `layoutRefresh` 比较最终序列化图与 `prefab_render` 刷新后的宽、高、X、Y，逐节点记录变化；隐藏分支记为 skipped。自定义脚本列在 `customComponentsNotExecuted`，无静态差异时仍标记 static_only/runtime_required，不能视为脚本行为已通过。发现变化保留候选并标记 needs_review，检查执行失败则阻止一键发布。

有最终矩形证据时，直接父级、相同锚点的 `AnchorArgs` 可生成持续对齐的 Widget；支持匹配该锚点的父级宽高拉伸。声明关系必须与已测矩形一致；跨节点、client 锚点、不完整关系、父自动布局和尺寸控制冲突保留静态结果并告警。Widget 使用向下为正的源 Y 偏移换算，不将两个锚点标志简单叠加。

`ButtonDisable`、`DisableCheck`、窗口 `Disable` 及源测量禁用状态影响 Button/Toggle 的 interactable；没有视觉测量时也读取 `CheckedWhenCreate`。Animate 使用动画组完整帧序列生成 `LegacyAnimate`，保留逐帧毫秒间隔，支持 LoopCount=-1 无限循环、0 停止、正数有限次数及 Reverse。逆向只改变方向，起始帧保留源事实；每次刷新至多推进一帧，结束停在末次显示帧。缺失资源时保留静态帧并告警；隐藏/停用时遵循 Cocos 组件暂停规则，旧引擎后台全局动画时钟尚未适配。

具有可解析选中/未选中图片的复选框会额外生成 `LegacyToggleVisual` 脚本组件，按状态更新 Toggle 的默认、悬停、按下、禁用图片；缺失的非默认图片退回该状态默认图。它不改变交互开关或分页显隐，不依赖本项目引擎启动时会清空的 checkMark。状态组只使用首帧，多帧动画、切换动画及字体状态仍需后续适配。脚本会响应 toggle 事件，并在 lateUpdate 检查未发事件的选中状态变化。

脚本与 meta 随生成结果写入 `assets/Scripts/IniToPrefab/`，文件名、UUID 和脚本类 ID 由内容确定；一键模式纳入既有事务发布、冲突检查和回滚。独立 `run/convert` 带脚本时要求输出位于 Creator assets 内；dry-run 不写文件，同内容脚本复用，已有文件内容或 UUID 冲突时停止。脚本适用于 Creator 2.4 JavaScript 组件运行环境；`prefab_render` 不执行脚本，实际 Creator/游戏原生 Lua 端的运行验收仍单独标为未完成。

内置 `prefab_tool` 已补充合法脚本 UUID（36 位及压缩 22/23 位）组件识别，继续校验节点引用，并拒绝任意未知类型名。补丁在 `ini_to_prefab/runtime/patches/script_component_predicate.cpp`。需要重建时使用 `python rebuild_prefab_tool.py --source <prefab_tool源码目录>`；要求 PATH 中有 zig，脚本复制源文件到临时目录后编译，只更新本项目内置 EXE 和哈希清单，不修改参考工程源码。

**第二批适配范围：**

| 功能 | 转换行为 | 保留的边界 |
| --- | --- | --- |
| WndNewScrollBar | 按 ScrollView 的 VerScrollBar/HorScrollBar、方向按钮和 SlideBtn 显式引用生成联动组件；支持拖动、按钮步进、轨道翻页、无范围时隐藏滑块及按步数比例调整滑块大小 | 仅绑定可确认的直接滑块；未绑定或 Lua 动态驱动的滚动条告警，不猜测内容。默认步长沿用旧引擎 10 像素，运行时可调整组件 stepSize。 |
| Text | 无布局快照时将 AutoSize 映射为 Label 自动尺寸；有快照时保持初始矩形，文字/字号等改变后由 LegacyTextSizing 重新测量。AutoEtc 用同字体 Label 测量并生成省略号，保留 fullText，空间变大时恢复全文 | 竖排、富文本片段和 AutoTip 的提示服务尚需专门适配；不得当作普通字符省略。 |
| WndEdit | 正确引用 Label/Sprite 组件；正文和占位文字分别解析字符串表，独立处理字号、字体、颜色、透明度、对齐、偏移；内边距在 EditBox 初始化及尺寸变化后重新应用 | 原生 HTML 输入覆盖层、选区/光标样式和数值过滤细则需要目标运行端验收。 |
| Handle | 保留原节点层级，支持块级换行、固定/可变行高、间距、行内和整体对齐、反向排列、自动尺寸以及隐藏项是否占位；树容器仅排列 TreeLeaf | RichText 文本内联片段、制表符和树展开/缩进不等价于普通节点排版，继续记录节点级告警；HandleType=6 保留近似原生 Grid。 |
| Flex | WndFlexContainer/FlexHandle/WndList/WndTreeList 通过 Yoga 处理行列、换行、主轴/交叉轴对齐、内外边距、grow/shrink/basis、宽高约束、宽高比、嵌套容器及 AutoLength 的交叉轴增长 | 不自动推断列表数据源或虚拟化。运行期新增排版项需登记组件 items，并同步 itemSettings；旧引擎 Yoga 版本与所带版本的边界差异须通过真实场景验证。 |

Yoga 使用随工具分发的 `yoga-layout-prebuilt@1.10.0` 浏览器构建，转换和运行不需要联网安装 npm 包。原始 tarball 的 SHA-512、源文件 SHA-256、打包变换和许可证来源记录在 `ini_to_prefab/runtime/vendor/provenance.json`，两份 MIT 许可证保留在生成模块头部。Flex 适配组件与 Yoga 模块一起按内容生成文件名与 UUID，并作为同一发布事务的资源；缺少依赖时拒绝生成。

完整回归使用 `python -m pytest -q`，需要 Python/pytest 和 PATH 中的 Node.js；Node.js 仅运行 JavaScript 逻辑测试，不是转换器或 Cocos 游戏运行时的依赖。

本机 CharacterPanel 第二批暂存检查保留 953 个源节点，生成 6 个动画、26 个 Handle、1 个 Flex、1 个滚动条和 8 个自动文本尺寸组件；255 个激活节点静态几何一致、700 个隐藏节点跳过、资源引用缺失为 0。另一个滚动条缺少可确认的绑定，6 个 Handle 涉及文本片段，仍有明确告警。此检查复用经哈希核实的源审计，资源从历史暂存基线只读准备，未覆盖正式工程，也未执行 Creator/原生 Lua 端交互验收。

**隐藏布局并行补查：** GUI、一键转换及分阶段审计默认使用最多 4 个独立 `ini_render` 进程。先查询默认状态，按原分节顺序构造并去重补查状态，再限量并行执行；快照编号、节点选用的快照、默认显隐和未完成布局的处理保持原串行语义。始终最多 4 个请求在途，工作线程只返回结果，由调用线程按提交顺序归档；失败时取消尚未开始的请求，等待已启动的请求结束并报错，不返回部分成功结果。分阶段 `audit --layout-workers 1` 可串行运行，允许值为 1–4；Python 的 `audit_ini(..., layout_workers=1)` / `collect_layout(..., workers=1)` 提供同样控制。每个快照的节点索引复用一次，避免逐节点重复建索引。

本机 `CharacterPanel` 串行/4 路并行对照（前后各一次、图集缓存命中）：审计从 73.0 秒降至 32.3 秒，减少约 56%；完整转换至渲染校验从 84.4 秒降至 45.4 秒，减少约 46%。279 份布局快照、完整审计数据、364 个资源文件和三张对照 PNG 均一致。输出使用独立临时目录，未发布正式资源；具体收益取决于处理器、磁盘和隐藏状态数量。

节点 key/fileId 由源分节身份与所属源界面的相对路径决定；内部渲染节点由所属控件与角色决定。对象数组下标和暂存目录不参与身份。多个源项目共用目标工程时，显式指定不同的 --identity-namespace。

```powershell
python -m ini_to_prefab.cli validate --ini '<source.ini>' --prefab '<candidate.prefab>' --out-root '<run>/render' --canvas-width W --canvas-height H --mode content
python -m pytest -q
```

content 比较对齐可见内容，不判断原位置；canvas 比较必须明确双方坐标原点。空白样本单独标记，结构校验和静态 PNG 不代表 Lua 运行通过。

图集准备输出 PNG、PLIST、游戏 JSON、ASTC 6×6 KTX 及各自的 `.meta`（共 8 个文件），KTX 使用目标工程 `Tools/Astcenc` 的编码器和 `-cl ... 6x6 -exhaustive` 参数。发布前验证 KTX 头、尺寸和压缩数据；暂存打包失败不留下该图集的部分输出；最终目录的已有目标由发布事务更新。

PLIST 的 `textureFileName` / `realTextureFileName` 必须指向最终 PNG 文件名，图集及所有 SpriteFrame 的 `rawTextureUuid` 必须匹配 `.png.meta`。`prepare-visual` 复用旧图集时在暂存副本修复这些关联，保留原 UUID、帧名和九宫边距；`plan` 拒绝引用纹理关联损坏的帧。静态渲染会按同名 PNG 兜底，因此图片能预览不能替代此项检查。新资源的全部 8 个文件参与计划哈希校验。

资源目录随 Prefab 一起导入 Creator 后，仍需检查实际编辑器显示。此步骤不更新正式游戏的 Lua 图集索引；迁移过程中保持现有帧名，以保留旧帧身份。

发布时先写所有 `.meta`，再写资源文件，最后写 Prefab；用于原子替换的短暂文件使用点号前缀，避免被 Creator 当作新资源导入。发布前检查整个 Creator assets 树（含目录链接）是否存在与本次输出重复的 UUID；发布后复核资源身份。成功报告中的 `resource-identities.json` 保存元数据路径、帧键与 UUID，以便区分文件级校验和后续 Creator 导入改写。旧结果包不能放在 Creator assets 内，否则可能与正式资源产生 UUID 冲突。

## Cocos 导入后检查/修复引用

如果 Cocos 完成导入后提示 missing UUID，在 GUI 中保持对应的源 INI 和 Prefab 输出目录，点击“检查/修复资源引用”。工具自动寻找该 Prefab 的成功转换报告，通过 `resource-identities.json` 中记录的元数据路径和帧键定位当前 UUID，只修复已失效的引用，不重打包图集，也不改写资源 UUID。已正常的 Prefab 只检查，不重复写入。

```powershell
python -m ini_to_prefab.cli repair-references --prefab '<project>/assets/Prefab/dx/Screen.prefab'
# 可显式指定对应的成功转换报告：
python -m ini_to_prefab.cli repair-references --prefab '<Screen.prefab>' --report '<reports/run/result.json>'
```

没有身份记录、资源/帧已删除、身份存在歧义或 UUID 冲突时停止修复并报告；旧版本报告缺少身份记录时需要重新转换。修复通过 prefab_tool 在临时副本进行，校验通过后发布，失败回滚；结果保存到 reports/，失败现场保留在 temp/。修复后重新打开 Cocos 中已加载的 Prefab。该入口执行一次检查，不持续监控编辑器，也不代表完成交互运行验收。

## 初始显隐与默认显示页

所有源节点（含 Wnd 窗口和根节点）的 `LockShowAndHide=1` 映射为 Prefab 的 `_active=false`；缺省或 `0` 默认显示。祖先隐藏由层级继承，不改写子节点自身 active。默认快照恢复和隐藏布局补查不会重新激活声明隐藏的节点。这里仅转换初始显隐，不实现旧引擎的显示锁定机制。

分页默认选择是下述显式例外，仅调整已绑定的 Page 根节点，不改变页内控件自身的隐藏状态。

每个 WndPageSet（包括内层组）默认只激活生成节点树中最靠上的已绑定 Page，其余绑定 Page 默认隐藏；普通子控件自身 active 不递归修改。对应页签选中状态及初始图片同步更新，规则统一适用于 GUI、一键 CLI 和分阶段生成。CharacterPanel 默认主组 Equipment、装备内组 StrengthenPage、阵营内组 Zhanjie；阵营父页隐藏时，其内层组仍保持自身默认状态。报告 pageDefaults 记录这些选择，截图比较中单独说明与源默认页不同的预期状态差异。

分页的 `ToggleObject.activateList` 仅绑定自己的 Page，`deactivateList` 留空，避免 Creator 编辑器初始化未选中页签时反向显示其他页面。不生成 `checkEvents` 或额外切页同步逻辑；本规则保证初始显隐，现有 `ToggleGroup` 静默取消选中时旧页面可能仍显示，后续切页互斥需由业务逻辑处理。
