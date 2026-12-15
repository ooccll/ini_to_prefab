# 端游 INI 到 Cocos Prefab

界面中的相对路径统一以 `JX3Client/Tools/IniToPrefab` 为基准。浏览选择或输入同盘路径后会显示相对路径，跨盘路径保留绝对形式。命令行显式传入的相对路径仍以当前工作目录为基准。

文档索引：[HD 工程属性映射](hd-native-mapping.md) · [正式图集与单图转换](official-resource-conversion.md) · [历史图集同步说明](atlas-sync.md) · [UIEditor 属性映射](uieditor-prop-map.md) · [文档与源码入口](source-reference.md)

DX 的 Button Target Drag 窗口热区、Follow Global UI Alpha 图片通用透明度、按钮提示和富文本词条等映射见 [DX 新增 UI 功能接入 INI 转 Prefab](dx-feature-integration.md)。通过动态模板检测清单生成 Node Load Prefab (EditorOnly) 标注的用法见[节点依赖采集工具](ui-dependency-tool.md#与-ini-转-prefab-配合)。

需要用最新转换规则刷新已发布的界面时，双击 `start_batch_gui.cmd`，参见[批量重新转换已有 Prefab](prefab-batch.md)。

批量转换某个目录里的 UITex 图集和独立图片时，可以直接使用 [独立资源转换工具](atlas-batch.md)。

同时给 UIAtlas 图集和 Texture 独立图片设置三分之一九宫边距时，使用[图片宫格设置工具](slice-tool.md)。

工具使用端游实际 INI、Lua、字体和图集。INI、Prefab 和源图集信息读取工具随 `ini_to_prefab/runtime/` 分发。图片转换调用源客户端对应 Cocos 工程的 `UITexToAtlas.py` / `TGAToPNG.py`，需要当前 Python 安装其依赖。原 INI 保留。一键模式先在工具目录暂存和校验，再更新最终目录中的相关资源并保留 UUID。分阶段创建要求目标文件尚未存在。

## 一键转换（推荐入口）

双击 `start_gui.cmd`，运行 `python -m ini_to_prefab`，或直接运行完整项目中的 `ini_to_prefab/gui.py` 打开图形界面。选择 INI 后点击“一键转换”。

“生成meta”每次打开界面时默认不勾选。未勾选时，Prefab 只输出 `.prefab` 文件，已有的 `.prefab.meta` 随预制保留，缺少的可由 Cocos Creator 导入时生成。勾选后工具会生成缺少的 `.prefab.meta`，已有的则沿用原 UUID。图集和图片资源的元数据仍随各自资源处理。

一键转换在目标路径已存在同名主预制或私有 Widget 时，会原位更新，并将旧文件各节点的 `cc.LuaBind` 合并到新预制。首次在本机转换也适用。例如，重新生成角色条目会直接更新 `LoginRoleList/WidgetWnd_Role.prefab`，沿用它的 META 和 UUID。脚本路径、进入回调开关、变量、常量、变量表、动画节点和淡入淡出片段都会保留。根节点直接对应，其他节点依次按稳定 fileId、相对根的唯一路径、两边都唯一的节点名匹配。被绑定的节点会在自动精简时保留。结果报告的 `luaBindMerge` 记录合并数量和脚本路径，各 Widget 在自己的报告条目中记录。

**已有私有 Widget 的 LuaBind 节点在新结构中缺失或无法唯一匹配时，工具跳过该 Widget，沿用原文件。** 主预制保留加载路径，其他模板继续转换。勾选“生成meta”也不会改写或补建这个 Widget 的 META。日志会说明原因，报告中可搜索 `widget_lua_bind_unmatched`。原 Widget 仍须通过最终结构和资源校验。主预制自身的绑定匹配失败、无效对象引用、绑定资源缺失仍会停止发布。迁移到新路径或直接刷新公共控件时也不会按此规则跳过。

LuaBind 变量按原绑定的节点匹配。运行时不依赖的隐藏字段 `cc.LuaVariable.type` 仅原样保留，工具不依据它检查组件、改绑节点或发出告警。

如果 INI 引用的图片文件不存在，或帧号超出源图集的范围，工具会将对应的图片引用留空，继续转换。界面日志逐项列出节点名、图片路径、相关帧号和缺失原因。转换后可在 `result.json` 中搜索 `missing_image_reference` 查看明细。

客户端根目录根据源 INI 所在的 `ui/Config/Default` 路径自动识别，界面不提供手动选择，也不使用旧 GUI 配置中保存的客户端路径。无法识别时提示重新选择该目录下的 INI。

默认目录

- Prefab 输出到 `../CocosCreator/project_hd/assets/Prefab`。
- 图集输出到 `../../JX3Native/ui/UIAtlas`。`project_hd/assets/UIAtlas` 的目录链接指向这里。
- 独立图片输出到 `../../JX3Native/ui/Texture`。`project_hd/assets/Texture` 的目录链接指向这里。
- 字体从 Prefab 所属工程的 `assets/Fonts` 读取。默认工程使用 `../CocosCreator/project_hd/assets/Fonts`。

转换按文件内容匹配 `assets/Fonts` 根目录中拥有有效字体 `.meta` 的 TTF/OTF，并引用其现有 UUID。多个匹配按路径排序选取。遇到源字体文件缺失、字体方案没有有效路径或目标没有内容匹配时，使用根目录的 `assets/Fonts/fzht_GBK.TTF`。源字体本身为 `fzht_GBK.TTF` 时也使用这个资源。需要使用方正黑体时，如果字体文件或 `.meta` 缺失，或 `.meta` 的 UUID、importer 无效，转换会报错。

字号、FontScale、字间距、颜色、描边、阴影和文本保持源方案。字体替换可能改变文字宽度，布局刷新检查记录测得的几何变化。校验包暂存选定的字体及 `.meta` 用于布局刷新和引用检查，同一字体只暂存一次。正式 Prefab 引用目标工程原有字体的 UUID。`visual-assets.json` 的 `fontPolicy=existing-or-fzht`、`fonts`、`fallbackFont`、`fontStyles` 记录绑定结果，最终报告的 `fontMappings` 和 `fallbackFont` 记录复用或回退原因。`font_fallback_to_fzht` 是非阻断告警。

“Prefab 输出根目录”选择一次即可。工具自动创建源 INI 在 `ui/Config/Default` 下的相对目录。例如，`Default/MessageBox/MessageBox_Task.ini` 发布到 `assets/Prefab/MessageBox/MessageBox_Task.prefab`，`Default/Screen.ini` 发布到 `assets/Prefab/Screen.prefab`。选择自定义根目录时，相对目录追加在所选根目录下。

更新旧版产物时，工具依据发布记录确认源 INI，随主预制迁移已有的 META，并保留 UUID 和 LuaBind。原先发布的 Widget 按已登记的名称迁移。当前清单中的 Widget 重新生成并合并原绑定。遇到来源不明的旧预制或迁移目标被占用时，日志会列出冲突路径。

图集和独立图片都保留源文件相对 `ui/Image` 的目录。选择 `UIAtlas/Event` 时，UITex 图集写到 `UIAtlas/Event`，独立图片写到 `Texture/Event`。选择旧工程 `assets/UIAtlas2` 的子目录时，仍沿用旧工程的资源布局。正式图集输出还须由目标工程 `Tools/SpriteNameToFile/SpriteNameToFile.ini` 的原扫描目录覆盖，以生成目标游戏索引。GUI 路径保存在工具根目录的 `gui-settings.json`，下次启动自动恢复。配置损坏时使用默认值。

**动态模板 Widget。** 节点依赖工具支持检测整个目录或单个 INI，结果自动包含 `conversion-manifest.json`。在转换界面选择「动态模板检测结果」后，有可导出的模板时，主预制和私有 Widget 放入 `<Prefab 输出根目录>/<Default 下的相对目录>/<INI 文件名（不含扩展名）>/`。无模板时主预制直接放在映射后的目录。同一包内不同模板或主预制需要同一文件名时，工具在私有 Widget 名称中加入源 INI 名。Widget 只包含目标分节子树。映射及调用证据见转换报告目录的 `widgets.json`。AI 建议默认不采用，需勾选已自行复核。Lua 动态创建实例由业务脚本负责。

**BaseClassWnd 公共控件。** 在一键转换中选择公共 INI 和包含引用方的检测清单，工具会按分节去重，首次转换就生成各界面需要的公共 Widget。例如，清单中有界面分别引用 `SearchWnd.ini` 的 `Wnd_Search_Logs` 和 `Wnd_Search_Logs_J` 时，会在 `BaseClassWnd/SearchWnd/` 下生成主预制和两个 Widget。无需手改清单。转换宿主时，明写的 `RefPath/RefNode` 无需清单，已发布的公共控件直接复用。[公共控件发布与旧路径处理](ui-dependency-tool.md#baseclasswnd-公共控件)

一键转换开始时，若已选清单中的 INI 或 Lua 快照过期，工具会重新扫描当前界面及相关依赖，写回检测结果并继续转换。自动重扫使用 `ui_dependency_tool/requirements.txt` 中的 Lua 扫描依赖。重扫后快照仍不一致、转换期间源文件变化或 Widget 校验失败时，整包停止发布。

命令行使用同样的最终目录模式：

```powershell
python -m ini_to_prefab --ini 'G:/HD/sword3-products/client/ui/Config/Default/Screen.ini'
python -m ini_to_prefab.cli auto --ini '<source.ini>' --prefab-root '<project>/assets/Prefab' --atlas-output-root '<atlas-directory>'
python -m ini_to_prefab.cli auto --ini '<source.ini>' --dependency-report '<conversion-manifest.json>'
```

自动执行工具检查、INI/Lua 审计、隐藏页布局补查、字面量 Lua 依赖查找、字体与图集准备、结构简化决策、计划预检、Prefab 生成、布局刷新、结构和资源引用检查。静态渲染对比由独立的 `validate` 命令执行。`--lua` 可重复添加业务脚本。`--preserve-hierarchy` 禁用结构删除。

普通控件的尺寸、位置和锚点按 INI 静态布局转换。转换器在默认状态、隐藏页补查和出图校验中均关闭布局探测器的 Lua 关键字扫描。独立预览默认仍提示脚本可能影响布局。普通 Handle 的运行时测高由业务脚本处理。旧审计用于生成新计划时会重新采集静态布局，沿用原来的隐藏页补查设置。

转换中使用 Lua 的四处用途是核实滚动框接线与步长、在结构精简时保留被引用的节点、审计调用和脚本依赖，以及按所选清单导出动态模板并标注宿主。Lua 审计可读取同目录同名脚本、界面根节点明确声明的脚本和显式提供的脚本。

**已有图片资源优先。** 一键转换按目标目录中已有的图集或独立 PNG 绑定 SpriteFrame UUID，沿用原有帧号映射和宫格边距。无需匹配旧缓存、源文件、打包工具或产物指纹。图集的 PNG、PLIST、JSON 和三份 META 或单图的 PNG 和 META 齐全、关联有效时直接复用。已有资源的文件不齐或引用无效时报告该路径。已有图集缺少某个控件所需的帧时，该图片引用留空并记录告警。`resourceCache` 记录复用和新生成的组数。

**生成与发布。** 目标目录中没有该组图片资源时才生成。只有发布新图集时才更新全局 Lua 图素索引。Prefab 同名更新时保留 UUID。暂存阶段校验资源关联，发布前核对本次读取和计划写入的文件是否发生并发变化。资源、目录 META、源切图、身份库、全局索引和 Prefab 的新增或更新参与同一事务。索引生成或最终校验失败时整组回滚，事务记录位于 `state/publications/`。

最终校验从目标工程回读本次生成和复用的资源 META，主预制、Widget 和动画共用同一份 UUID 索引。Prefab 引用的 Cocos 内置材质 `builtin-2d-sprite` 无需在工程中查找。只有清单外的引用才触发补充查找，找到所需 UUID 后暂停，后续引用可继续查找。仍有缺失时整组回滚。发布前对新增或变更的 UUID 仍执行工程范围的冲突检查。

历史缓存验证见 [旧图集同步说明](atlas-sync.md)。当前正式工具接入的 Creator 导入、重启和渲染验证见 [正式图集与单图转换](official-resource-conversion.md)。

临时数据位于工具根目录 `temp/<任务ID>/`。原生工具通过临时 ASCII 盘符访问中文目录，实际数据仍在本任务目录中；无法建立映射时直接报告错误。成功保存 `reports/<任务ID>/result.json`、简化/保留原因、决策和运行时摘要，然后清理本次临时数据；失败保留现场。清理失败单独提示，不清理历史任务，也不沿目录链接删除其他资源。GUI 提供打开 Prefab 和报告目录的按钮。

**自动精简边界：** 工具逐项检查结构、变换、显隐、组件和引用；发现节点的直接 Lua 引用时保留节点并说明原因。仅发现关联 Lua、未发现该节点直接引用时，允许通过全部静态检查的 Handle 折叠和按钮背景合并，并在精简审查及转换报告中记录 `lua_indirect_access_unverified` 告警。不调用模型、不伪造 `luaReviewed=true`；“保留原层级”、最终布局、INI/组件引用、父 Layout 等检查继续生效。动态 Lookup、Lua 移植和引擎交互验收仍需人工处理。

显式传入 `--out-root <尚不存在的目录>` 时，Prefab、资源和完整中间报告保存在独立结果包内。该参数不能与 `--prefab-root` / `--atlas-output-root` 同用。此模式的 `--atlas-root` 和 `--imported-font-root` 指定复用来源。已绑定的动画仍由目标工程提供，引用路径记录在 `result.json` 的 `resourceReferences.external` 中。

运行环境包括 Python 3.12+、Pillow，完整项目内的 EXE 和工具清单，源客户端关联 Creator 工程的 TexturePacker，以及目标 Creator 工程的 SpriteNameToFile 索引工具。单独运行 `validate` 还需要 NumPy。

## 分阶段执行

从本项目根目录执行：

```powershell
python -m ini_to_prefab.cli check-tools
python -m ini_to_prefab.cli audit --ini '<client>/ui/Config/Default/Screen.ini' --probe-hidden-layout --out '<run>/audit.json'
python -m ini_to_prefab.cli prepare-visual --audit '<run>/audit.json' --client-root '<client>' --atlas-root '<existing-atlas>' --assets-root '<run>/project/assets' --atlas-subdir 'UIAtlas' --imported-font-root '<imported-fonts>' --out '<run>/visual-assets.json'
python -m ini_to_prefab.cli plan --audit '<run>/audit.json' --client-root '<client>' --visual-assets '<run>/visual-assets.json' --identity-namespace '<project>' --decisions '<run>/decisions.json' --out '<run>/plan.json'
python -m ini_to_prefab.cli run --plan '<run>/plan.json' --prefab '<run>/project/assets/Prefab/Screen.prefab' --report '<run>/result.json' --dry-run
```

检查计划后去掉 `--dry-run` 生成候选。没有结构简化时可省略 `--decisions`。分阶段和独立结果包默认读取 `project_hd/assets/Fonts`，可用 `--imported-font-root` 指定其他已有 Creator 字体目录。两种模式都按内容匹配或回退到该字体目录根下的方正黑体，并将所选字体复制到校验包。`prepare-visual` 的 `--atlas-subdir` 默认使用 `UIAtlas`，需要沿用旧包结构时可显式指定 `UIAtlas2/dx`。`audit` 与 `plan` 将报告写到调用方指定位置。

**中间报告存储：** `audit.json` 的 `layout`、`plan.json` 和生成报告的 `layoutContract` 使用共享文件引用，包含 `format: gzip-json-v1`、相对路径及压缩文件 SHA-256。完整布局证据保存为同目录的 `layout-<sha256>.json.gz`，使用紧凑 UTF-8 JSON 和 gzip 一级压缩，按快照分块编码；一键任务内只编码一次。小报告仍使用缩进 JSON，资源 JSON、Creator `.meta` 和发布日志格式不变。

移动或复制报告时，一起携带引用的 `.json.gz` 文件；分阶段命令把报告写到其他目录时会自动复制共享文件。现有 CLI 自动读取新版引用和旧版内嵌布局报告；缺少文件、压缩损坏、格式不支持或哈希不符时停止并报错。Python 调用 `from ini_to_prefab.report_io import read_report`，再用 `read_report(Path('plan.json'))` 获取与旧版一致的完整字典。`write_report` 保存新版格式；用同一个 `ReportStore` 复用布局时，注册后的布局应保持只读。`run`、`convert` 的终端输出为状态、告警、阶段和报告路径摘要，完整结果从报告读取；`--dry-run` 仅输出摘要，不创建报告或压缩文件。成功发布的临时清理、失败现场和独立结果包的保留规则不变。

本机 `CharacterPanel` 历史对照包含 953 个源节点、279 份布局快照，优化前后各测一次。三份报告及共享文件从 2.26 GB 降至 23.9 MB，报告保存耗时从 49.5 秒降至 2.49 秒，减少约 95%。当时包含静态渲染校验的流程从 211.6 秒降至 168.8 秒，减少约 20%。两次均以相同的正式资源作为只读复用来源，并将结果写入独立临时目录。完整布局数据、归一化任务路径后的其余报告字段、Prefab 和三张对照 PNG 均一致。该结果是本机单轮测量，其他界面和机器的收益取决于报告体积和磁盘速度。

布局使用源工具的 final stableRect，隐藏分支和分页补查保留独立状态快照；未得到最终矩形的节点单独记录，不用预排冒充最终布局。文本、字体、描边、阴影、按钮状态组、九宫边距和单图按源事实映射。动态约束保存为 layoutContract，未完成的运行时行为仍标记 needs_review。

**转换边界：只使用目标工程已有功能。** 不新增组件类型，不生成或发布适配脚本和额外运行时库。原有 Layout、Widget、Button、Toggle、ToggleObject、EditBox、Label、Sprite 等组件继续按源事实设置；不能等价表达的行为保留静态结果、原始约束和告警。

**图文自动换行。** 固定尺寸的 `HandleType=3` 直接生成 `cc.Layout` 的 `Wrap + NONE`，按每行最高项确定行高。`HAlign=1` 时逐行居中，父子 Handle 各自保留原尺寸和节点层级。行内 Label 清空时不占位，业务脚本可直接更新文案。特殊文字、锚点冲突或测量数据不完整时保留父级 Wrap 并记录 `hd_wrap_partial`。显式滚动布局优先，自动尺寸 Handle 另按原有尺寸规则转换。

可运行 `node tests/verify_layout_cell_margin.js` 核对 DX 引擎的换行、动态居中与空文字行为。使用已配置 DX 引擎的 Creator 2.4.9 时，可运行 `python tests/verify_dynamic_centering.py` 在隔离工程中检查连续更新 Label 后的居中、节点身份和兄弟位置。验证工程和报告仅写入 `temp/dynamic-centering/`。

**节点定位。** 转换后的普通子节点使用已有 `cc.Widget`，默认按 `ON_WINDOW_RESIZE`（序列化值 `1`）刷新。HD 尺寸跟随节点使用 `ALWAYS`（值 `2`），目标改尺寸时同一个 Widget 也会刷新位置。普通非文字节点默认使用 Left/Top。文字节点按旧 INI 的 `HAlign/VAlign` 映射 Anchor 和 Widget，水平左、中、右对应 `LEFT`、`HORIZONTAL_CENTER`、`RIGHT`，垂直上、中、下对应 `TOP`、`VERTICAL_CENTER`、`BOTTOM`。直接父级 `AnchorArgs` 优先于测量结果，因此父级居中的文字会保留 HorizontalCenter/VerticalCenter。根节点由 Prefab 使用方定位。Layout、ScrollView 内容和滚动条滑块由对应原生组件控制。运行期间脚本可调整 Widget 偏移或显式刷新布局。转换报告的 `positioning` 字段记录每个节点的定位方式、对齐值和跳过原因。

**输入框尺寸跟随。** 转换 `WndEdit` 时，工具给三个自动生成的子节点添加四边拉伸的 `cc.Widget`，目标为父 EditBox，刷新模式为 `ALWAYS`。`BACKGROUND_SPRITE` 四边为 0。`TEXT_LABEL` 使用 `PaddingLeft/Right/Top/Bottom`。`PLACEHOLDER_LABEL` 使用独立的 `PlaceholderLeft` 和 `PlaceholderTop`，右、下为 0。未配置的边距默认为 0。INI 中另行声明的子控件沿用各自的布局规则。

| 功能 | 当前转换方式 | 未等价部分 |
| --- | --- | --- |
| Handle / WndContainer | 固定尺寸的 `HandleType=3` 直接使用 [Wrap 自动换行](dx-feature-integration.md#313-wrap-自动换行)。[WndContainer 自动排版](dx-feature-integration.md#WndContainer) 使用 Grid，有直属 Handle 时将窗口子项放入独立 Layout 层。显式滚动布局优先 | `HandleType=1/2/4` 仍需核对特殊排版条件。新增排版层会改变窗口子项的路径，报告中的 `windowLayout.targetPaths` 列出相对路径。多行整组居中的固定留白需要在内容范围变化后复核 |
| 锚点 / 大小关联 | 使用现有 Widget 表达挂靠。HD 工程支持独立的尺寸目标、宽高开关及各轴增量，详见 [Widget 尺寸跟随](hd-native-mapping.md#widget-尺寸跟随) | 目标不唯一、同轴成环或无法等价表达时保留静态结果并报告原因 |
| 按钮 / 复选框 | HD 支持普通按钮四态字体和特效、勾选框八态图和特效及五项字体。分页继续使用 ToggleObject/ToggleGroup | 多帧状态组、独立禁用悬停和无法唯一绑定的文字或特效保留源证据及告警 |
| Animate | 优先复用界面目录中与节点同名的 `.anim`。缺少片段时，按源 UITex 动画组的帧序、每帧毫秒数、方向和循环次数生成 `assets/Animation/<Prefab 相对目录>/<Prefab 名>/<节点名>.anim`，绑定到 `cc.Animation` 并自动播放。重新转换沿用已有片段和 UUID。LoopCount=0 保持静止 | 候选有歧义、资源损坏、缺帧或帧间隔无法还原时保留静态画面并记录告警。播放使用 Cocos 累计时间，卡顿后的当前帧可能与旧客户端不同 |
| Text | 使用 Label。支持相应能力的 DX 可转换竖排、列方向和间距。多行全显在文字框可扩张时使用横排 ResizeHeight 或竖排 ResizeWidth。[Wrap 行内多行文本](dx-feature-integration.md#313-wrap-自动换行)保留声明宽高、多行开关和垂直对齐对应的锚点，使用 Overflow.NONE 由父级拆行。在已映射的 FlexHandle Grid 内，固定宽高文字沿用固定排版尺寸。刷新后的差异记录在 layoutRefresh | 支持相应开关的 DX 可转换横排单行固定框的 `AutoEtc` 与 `AutoTip`。不能等价表达的文字排版记录源设置与告警 |
| WndEdit | 数字（`Type=0` 或缺省）映射为 `NUMERIC(2)`。英文（`Type=1`）和汉字（`Type=2`）在 `MultiLine=0` 或缺省时使用 `SINGLE_LINE(6)`，在 `MultiLine=1` 时使用 `ANY(0)`。密码框启用密码遮罩，文本密码使用 `SINGLE_LINE(6)`。保留文本和占位标签、背景组件引用、独立字符串表、字体、颜色和透明度 | 英文模式也可输入中文。输入模式和源约束的差异见 `editbox_input_mode_partial` 告警。四边拉伸无法保证占位文字的最小单行高度。当前 HD 导出器保留三个子节点、挂靠目标和边距，但固定写入 `isAlignOnce=true`，游戏内改尺寸后的刷新取决于客户端 |
| WndNewScrollBar | HD 工程把直属轨道、滑块及方向按钮绑定到 `cc.Scrollbar` 和 `cc.ScrollView`，按源步长换算滚轮与按钮位移。满足迁移条件的同级方向按钮移入轨道 | 无法迁移的方向按钮、不能等价的翻页距离、双轴滚轮和滚动动画在报告中说明。旧工程沿用已有的显示同步映射 |
| FlexHandle / WndFlexContainer | DX 按主轴和对齐方式生成横排、竖排、Grid 或 Wrap。WndFlexContainer 的直属 Handle 留在排版层外。支持固定外边距、经核实的自动长度和单个窗口填满行内剩余宽度 | 单项填宽按初始同排占宽计算，显隐变化需业务同步。反向排列、无法核实的伸缩、自动边距等保留静态结果与告警。见 [窗口 Flex 分层](dx-feature-integration.md#wndflexcontainer) |

`CleanDxPanel` 的外层列表宽 401，两个信息组各宽 200，默认并排，说明文字独占下一行。外层与两个信息组都使用横向起排的 `cc.Layout` Grid，尺寸模式为 NONE。组内自适应 Label 按文字测量，固定尺寸的多行说明按自己的宽度折行。支持尺寸跟随的 HD 工程继续用 Widget 让两组高度分别跟随标题高度加 10、加 0，说明宽度跟随第二组宽度加 171。业务代码更新百分比、分钟数或节点显隐后，由引擎重新排版。

容器的可用宽度需要容得下最宽的单个子项。新版 DX 在计算占宽时计入子项左右外边距。上述信息组的高度跟随标题，数值被挤到第二行时，组高仍按这条尺寸关系计算。转换报告的 `flex_grid_limits` 记录单项占宽限制及旧目标末项底边距的回退。

源节点以 INI 分节标识，辅助节点以所属分节和用途标识。不同父节点下可以使用相同的显示名。生成背景、事件文字、特效或拖动热区时，只在同一父节点下遇到名称冲突才在末尾追加 `_`。折叠 Handle 如果会使上提的子节点与现有子节点同名，自动转换会保留该 Handle。重新转换旧 Prefab 时，原来仅因其他分支同名而追加的下划线会消失，节点的 `fileId` 保持稳定。按旧名称路径访问这类辅助节点的脚本需要同步更新。

生成报告及一键结果中的 `layoutRefresh` 比较序列化图与 `prefab_render` 刷新后的宽、高、X、Y，逐节点记录变化；固定尺寸不代表 Layout 不会重排子节点。隐藏分支标记 skipped，静态几何相同不代表游戏交互通过。发现变化保留候选并标记 needs_review；检查执行失败阻止一键发布。

百分比图像使用原生 `cc.Sprite` 的填充模式。图片类型 1–4 按水平或垂直方向裁切，5、13、14、15 以图像中心做径向填充，保留起始角和显示或隐藏方向。各类型的起点、范围和 HD 导出限制见[百分比图像](hd-native-mapping.md#百分比图像)。

7/8/9 的翻转及 6 的弧度旋转只作用于内部 Sprite 渲染节点，源子节点与点击区域不跟随图片变换。按钮的绘制区域使用未裁切尺寸，避免对已裁切或变换的 paintRect 再处理一次。图片模式 16–19 可使用 HD 实时背景模糊，17–19 分别保留九宫、左中右三宫和上中下三宫切片。共享帧边距冲突和过小切片目标仍报告差异。窗口拖动热区和图片毛玻璃的转换条件见 [HD 工程属性映射](hd-native-mapping.md)。

普通按钮和勾选框的 Target 指向直属底图节点 `Image_Bg`。INI 的 `Alpha` 设置该节点的透明度，文字和其他内容使用各自节点的透明度。`WndButton` 和 `WndCheckBox` 下所有层级的 Item 均不因 `EventID` 额外生成 `cc.Button`，独立点击事件也遵循此规则。控件启用「哑窗口」且直属 Handle 勾选「鼠标事件区域」时，父 Button 或 Toggle 使用该 Handle 的矩形作为点击范围。详见[普通按钮](hd-native-mapping.md#普通按钮)和[勾选框](hd-native-mapping.md#勾选框)。

其他 Item 的 `EventID` 按 KGUI 位定义识别鼠标交互，包括悬停、移入移出、移动、区域检测及滚轮。这些节点生成原生 `cc.Button`，关闭默认视觉过渡。缺省、零值和仅键盘事件不加按钮，已有 Button、Toggle 等交互组件不重复添加。交互文字的 Label 与描边、阴影保留在内部显示子节点，原节点保留名称、交互矩形和源子节点，避免目标导出器将它识别为 Button 后丢失文字。`visualBindings.itemEvents` 保存原掩码、映射和未实现位。Button 只提供基础交互，未严格复刻源事件过滤，也不自动迁移右键、双击、拖拽、滚轮或旧 Lua 回调。

`SFX`、`WndSFX` 的 `Scale` 映射到承载现有 `cc.SFX` 的原生节点缩放，在锚点变换后与 `PivotScaleX/Y` 相乘一次。缺省为 1，非正数按源运行时保留初始 1；无效数值记录告警。包含源子节点或鼠标交互时，仅内部特效节点缩放，避免改变其他内容和交互范围；普通叶节点直接设置自身缩放，例如 `Scale=5.300` 输出为 5.3。此映射保留静态特效缩放，不代表已迁移 Tween 动画或验证了游戏 PSS 播放效果。

特效透明度使用原生节点 `Opacity`：`SFX` 的 `Alpha` 为 0～255 整数，缺省 255；`WndSFX` 的 `Alpha` 为 0～1，缺省 1，转换时乘 255 后截断并限制到 0～255，例如 `0.5 → 127`、`1 → 255`。节点颜色 Alpha 与 Opacity 保持一致；内部特效显示节点保持 255，从父节点继承透明度，避免重复相乘。目标导出器保留节点 opacity 和透明度继承设置。

PivotX/Y、PivotScaleX/Y、PivotRotate 使用 Node 已有的锚点、坐标、缩放、四元数、角度和 skew 属性；转换补偿 KGUI 与 Cocos 的嵌套变换顺序，并用原生状态工具核对世界顶点。祖先矩阵退化时告警；嵌套补偿是转换时的静态结果，修改祖先变换后需要重新验证。遇到与 Pivot 冲突的 Widget 会禁用并记录原因。文本探针缺少信息时回退到源文字/字体方案，应用 FontScale 后只计算一次字号和字间距，不把未测文字清空。

此前试验性 Legacy* 脚本、Yoga 依赖和脚本发布逻辑已移除。包含 runtimeAssets、非允许组件类型或旧版生成动画的计划需用当前工具重新执行 plan。已有动画的 `.anim` 和 `.meta` 作为只读输入，发布前检查其内容和 UUID。

发布校验会检查原生动画内部的 SpriteFrame 引用。动画帧 UUID 失效时，“检查/修复资源引用”会提示在目标工程修复对应片段。布局静态工具不执行动画时间轴或滚动交互；原生组件配置和资源校验通过不代表已完成游戏运行验收。

完整回归使用 `python -m pytest -q`，不再依赖 Node.js 或 npm 包。新增能力前应先核实目标引擎已有组件；禁止用新组件或运行时脚本补齐。

**隐藏布局并行补查：** GUI、一键转换及分阶段审计默认使用最多 4 个独立 `ini_render` 进程。先查询默认状态，按原分节顺序构造并去重补查状态，再限量并行执行；快照编号、节点选用的快照、默认显隐和未完成布局的处理保持原串行语义。始终最多 4 个请求在途，工作线程只返回结果，由调用线程按提交顺序归档；失败时取消尚未开始的请求，等待已启动的请求结束并报错，不返回部分成功结果。分阶段 `audit --layout-workers 1` 可串行运行，允许值为 1–4；Python 的 `audit_ini(..., layout_workers=1)` / `collect_layout(..., workers=1)` 提供同样控制。每个快照的节点索引复用一次，避免逐节点重复建索引。

本机 `CharacterPanel` 历史对照在图集缓存命中时各测了一次串行和 4 路并行。审计从 73.0 秒降至 32.3 秒，减少约 56%。当时包含静态渲染校验的流程从 84.4 秒降至 45.4 秒，减少约 46%。279 份布局快照、完整审计数据、364 个资源文件和三张对照 PNG 均一致。结果保存在独立临时目录。具体收益取决于处理器、磁盘和隐藏状态数量。

节点 key/fileId 由源分节身份与所属源界面的相对路径决定；内部渲染节点由所属控件与角色决定。对象数组下标和暂存目录不参与身份。多个源项目共用目标工程时，显式指定不同的 --identity-namespace。

转换器生成的背景图片子节点默认命名为 `Image_Bg`。同级名称冲突时，在末尾追加下划线直至名称可用。

单独运行 `validate` 可生成 `legacy.png`、`prefab.png`、`diff.png` 和 `validation.json`，用于比较两端静态预览。

```powershell
python -m ini_to_prefab.cli validate --ini '<source.ini>' --prefab '<candidate.prefab>' --out-root '<run>/render' --canvas-width W --canvas-height H --mode content
python -m pytest -q
```

content 比较对齐可见内容，不判断原位置；canvas 比较必须明确双方坐标原点。空白样本单独标记，结构校验和静态 PNG 不代表 Lua 运行通过。

UITex 通过正式工具生成 PNG、PLIST、含 `animates` 的游戏 JSON，本工具补充三份 `.meta`。`.ktx` 和 `.ktx.meta` 无需提供。`icon` 和 `item_pic` 的单帧 UITex 裁为独立 PNG 并生成 PNG META，写入 `Texture`。这两个目录的多帧 UITex 和其他目录的 UITex 以图集格式写入 `UIAtlas`。独立 TGA 通过正式工具按同名 CFG 的 PreSize 缩放还原尺寸，仅输出 PNG 和 `.meta`。无 CFG 时使用 TGA 实际尺寸，工具回退警告记录到报告。PNG 直接使用，其余已支持普通图片转独立 PNG。单图 SpriteFrame 覆盖最终整图，`_atlas` 为空。发布前校验产物完整性和资源引用，失败不发布部分结果。

PLIST 的 `textureFileName` / `realTextureFileName` 必须指向最终 PNG 文件名，图集及所有 SpriteFrame 的 `rawTextureUuid` 必须匹配 `.png.meta`。`prepare-visual` 为分阶段流程在暂存副本准备资源，`plan` 校验纹理关联。图集的 6 个文件、单图的 2 个文件参与计划快照校验。

新图集的打包参数和帧名由正式 UITexToAtlas 决定，`src-root` 固定为 `client/ui/Image`。正式工具优先使用同名 TXT 帧表的拼音名称，并在 JSON 的 `frame` 字段记录原帧号。TXT 空 File、缺行或读取失败时遵循源码回退为数字名称。生成资源时把宫格边距写入共享 SpriteFrame，同一帧的不同宫格要求按轴合并。复用已有资源时沿用原有边距，缺少所需边距则记录告警。Prefab 和动画按 UUID 引用正式帧。具体接口和验证方式见 [正式图集与单图转换](official-resource-conversion.md)。

正式发布将源切图保存到 Creator 工程的 `<图集目录相对 assets 的路径>/<图集相对路径>/`，默认是 `project_hd/UIAtlas/<图集相对路径>/`。资源就位后，在临时工作目录运行目标工程的 `SpriteNameToFile.exe`，沿用原配置的扫描目录和顺序。生成并校验全局 `UISpriteNameToFileTab.lua` 后发布 Prefab。索引超时为 120 秒，失败时整组回滚。独立结果包和 `prepare-visual` 在包内生成切图及资源。损坏 META 的原文备份保存到 `state/atlas-meta-backup/`，身份记录保存到 `state/atlas-identities/`。

资源目录随 Prefab 一起导入 Creator 后，仍需检查实际编辑器显示和业务行为。集成验证脚本 `python tests/verify_official_resources.py` 在隔离工程验证正式工具产物、Creator 2.4.9 导入与重启、原生 SpriteFrame 和实际渲染，不改正式资源。旧 `verify_atlas_parity.py` 仅验证保留的历史打包函数。

发布时先写所有 `.meta`，再写资源文件和源切图，然后生成并发布游戏索引，最后写 Prefab。用于原子替换的短暂文件使用点号前缀，避免被 Creator 当作新资源导入。同一 META 路径和键下的 UUID 保持原值时，工具复用该资源身份。新增 UUID 或改变 UUID 定义位置时，发布前扫描 Creator assets 树及目录链接，检查本次引入的定义是否冲突。发布后复核资源身份和 Prefab 引用。成功报告中的 `resource-identities.json` 保存元数据路径、帧键与 UUID，以便区分文件级校验和后续 Creator 导入改写。旧结果包放在 Creator assets 内可能与正式资源产生 UUID 冲突。

## Cocos 导入后检查/修复引用

如果 Cocos 完成导入后提示 missing UUID，在 GUI 中保持对应的源 INI 和 Prefab 输出目录，点击“检查/修复资源引用”。工具自动寻找该 Prefab 的成功转换报告，通过 `resource-identities.json` 中记录的元数据路径和帧键定位当前 UUID，只修复已失效的引用，不重打包图集，也不改写资源 UUID。已正常的 Prefab 只检查，不重复写入。

```powershell
python -m ini_to_prefab.cli repair-references --prefab '<project>/assets/Prefab/Screen.prefab'
# 可显式指定对应的成功转换报告：
python -m ini_to_prefab.cli repair-references --prefab '<Screen.prefab>' --report '<reports/run/result.json>'
```

没有身份记录、资源/帧已删除、身份存在歧义或 UUID 冲突时停止修复并报告；旧版本报告缺少身份记录时需要重新转换。修复通过 prefab_tool 在临时副本进行，校验通过后发布，失败回滚；结果保存到 reports/，失败现场保留在 temp/。修复后重新打开 Cocos 中已加载的 Prefab。该入口执行一次检查，不持续监控编辑器，也不代表完成交互运行验收。

## 初始显隐与默认显示页

所有源节点（含 Wnd 窗口和根节点）的 `LockShowAndHide=1` 映射为 Prefab 的 `_active=false`；缺省或 `0` 默认显示。祖先隐藏由层级继承，不改写子节点自身 active。默认快照恢复和隐藏布局补查不会重新激活声明隐藏的节点。这里仅转换初始显隐，不实现旧引擎的显示锁定机制。

分页默认选择是下述显式例外，仅调整已绑定的 Page 根节点，不改变页内控件自身的隐藏状态。

每个 WndPageSet（包括内层组）默认只激活生成节点树中最靠上的已绑定 Page，其余绑定 Page 默认隐藏；普通子控件自身 active 不递归修改。对应页签选中状态及初始图片同步更新，规则统一适用于 GUI、一键 CLI 和分阶段生成。CharacterPanel 默认主组 Equipment、装备内组 StrengthenPage、阵营内组 Zhanjie；阵营父页隐藏时，其内层组仍保持自身默认状态。报告 `pageDefaults` 记录这些选择，并以 `expectedStateAdjustment` 标注与源默认页不同的预期状态差异。

分页的 `ToggleObject.activateList` 绑定自己的 Page。两个页签和两个页面均可独立激活的双页组，其 `deactivateList` 同时绑定对页，切页时显示本页并隐藏对页。其他分页组沿用单页绑定来保证初始显隐，运行期间的多页互斥由业务逻辑处理。

目标工程支持 ButtonExt 时，已绑定的 HD 页签在 Toggle 同节点生成 ButtonExt。切图目标是独立 Sprite，八个状态全部有可解析的贴图时启用原生切图。对于普通模式的非分块图，禁用和禁用悬停都指向越界组，且已核实源图左上角透明时，可复用目标工程的现有透明图帧。报告的 `transparentDisabledStates` 记录使用的资源。其余缺图状态保留初始静态效果，报告的 `unavailableStates` 记录状态和原因。
