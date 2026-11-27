# DX 新增 UI 功能接入 INI 转 Prefab

截至 2026-11-27，目标为 DX（`CocosCreator/project_hd`，本机 SVN r6191），对照为 VK（`CocosCreator/project`，本机 SVN r2006563）。两者均使用 Creator 2.4.9。转换器基线为 Git `3dedb79`。新增映射只使用目标已安装的组件和资源，无法等价转换时保留静态结果、源字段和告警。下面的“已接入”指可在转换器中找到生成路径，实际游戏表现按文末步骤验收。本页记录实施计划，已有转换规则和样例见[现行属性映射](hd-native-mapping.md)，本机工程与旧 KGUI 源码位置见[源码入口](source-reference.md)。

**建议先修两个已复现的能力误判，再开发目标拖动、按钮提示和不规则热区。** 文字、毛玻璃、跨节点布局、交互滚动条已有实现，后续主要补兼容和验收。

## 1. DX 的七个制作工具如何接入

| DX 工具（位于 `project_hd/packages/`） | 转换器的交付内容 | 当前状态 |
|---|---|---|
| 字体方案 `font-scheme-editor` | 将旧字体编号和已验证的样式关联到 Label 或控件状态。在 Creator 中继续维护字体、描边、阴影。 | 普通 TTF Label 和 Button 已接入。Toggle 五态需修复版本探测。 |
| 公共颜色库 `color-library-editor` | 有显式 `FontColor`，且源、目标同名 RGB 一致时，写入字体方案的颜色覆盖。公共颜色的引用查询与修改由插件提供。 | 已有颜色核验和静态回退。 |
| 六档字号 `font-scale-toolbar` | 用生成的 Label 在 −2、−1、0、+1、+2、+3 档检查换行、裁剪、遮挡。关闭后仍以原始字号保存。 | 复用 Creator 工具，无需在转换器生成六份样式。 |
| 多语言字符串表 `localization-editor` | 保留表路径、词条和基础文案，便于在 Creator 中搜索、换绑与维护。 | 已支持普通 Label。RichText、提示绑定及整份预制的联合计数待补。 |
| 按钮多边形热区 `button-hit-area` | 把旧窗口命中位图转换为可在 Inspector 编辑的轮廓。插件也可手绘或从透明底黑色 PNG 生成。 | 当前仅记录 `AreaFile`，自动转换待补。 |
| 拖动区域 `drag-area-editor` | 生成热区和目标之间的有效引用，例如拖标题栏移动所属窗口。 | 已生成矩形热区，指定窗口与加载时自动绑定待补。 |
| 层级引用定位 `hierarchy-reference-reveal` | 保留正确节点引用，使制作人员可点击字体目标、拖动目标、滚动条等字段，在树中定位。 | 复用 Creator 插件，验收引用经过节点精简、重排和重新保存后仍指向原目标。 |

## 2. 优先修复能力探测

在本机对上述 DX 执行 [load_hd_project / HdCreator.capabilities](../ini_to_prefab/target_creator.py)，12 项中有 10 项为真，`buttonTouch` 和 `toggleFonts` 为假。两项均可在当前 DX 引擎和导出器中找到实现。VK 走原有转换路径。开发时保留逐项探测及输入文件摘要，使旧版 DX、当前 DX、VK 各自使用能实际导出的字段。

| 能力 | 误判原因与改动位置 | 完成标准 |
|---|---|---|
| Button 触摸扩展 | 旧探针在 `Button.js` 中查找 `buttonExt.freedrag`。r6191 改用 `DragBindings.getNativeFreeDrag(buttonExt)`，并兼容读取 `_freedrag` 和 `freedrag`。在 `target_creator.py` 识别新旧读法，把“支持基础触摸扩展”和“能绑定目标拖动”分别判定。 | r6191 上恢复 `buttonTouch=true`。旧 DX 继续生成其支持的触摸字段，VK 保持原有序列化结果。 |
| Toggle 五态字体 | 旧探针查找 `toggleStates(buttonExt)`。r6191 的 `Toggle.js` 改为 `toggleStates(source)`，`FontSchemes.stateSource` 优先用 Toggle，也能回读旧 ButtonExt 的有效引用。转换器目前把五态写在 ButtonExt。调整[字体状态绑定](../ini_to_prefab/hd_controls.py)及探针，按目标版本选择唯一持有者。 | 新产物、旧 ButtonExt 样例都能导出同一个文字目标和五个预期 ID。前四项在 `fontSchemes`，已选常态在 `checkedNormalFontSchemeId`。Creator 保存重开后保持一致。 |

可复现的基线用例是 [test_hd_frame_drag.py](../tests/test_hd_frame_drag.py) 中的 `installed_hd_exporter`，当前停在 `buttonTouch` 断言。已有按钮和 Toggle 字体单测中有手工传入能力值的样例，修复时还需跑真实安装工程的探测和导出。

## 3. 待开发的四类属性映射

### 3.1 窗口拖动目标

[frame_drag.py](../ini_to_prefab/frame_drag.py) 已将 `WndFrame.IsCustomDragable` 和 `DragAreaLeft/Top/Width/Height` 转成无贴图的矩形 Button，保留左上偏移、尺寸和前景控件点击优先级。目前即使创建成功也会报告 `frame_drag_target_unavailable`。

- 在热区节点保留普通 `cc.Button + cc.ButtonExt`。按当前 DX 序列化契约启用目标模式（`_targetDragMode=1`），关闭自身自由拖动，将 `_N$dragTarget`（导出器兼容旧字段 `dragTarget`）的节点引用指向源窗口。窗口就是预制根时可用默认根。嵌套窗口必须指向对应祖先。参见 DX 的 `CCButtonExt.js` 和 `core/parser/DragBindings.js`。
- 绑定目标时，DX 要求独立导出的预制根有且只有一个带有效 `scriptPath` 的 `cc.LuaBind`。现有生成流程没有通用的根脚本绑定来源。有可验证的现成绑定才启用自动拖动。缺失绑定、目标不在同一祖先链、保留变量名冲突时，保留热区，记录具体原因。由 DX 导出器生成 `_dragHandle_N`、`_dragTarget_N`、`_dragCount`，客户端加载时自动绑定。
- 分别拖动根窗口和嵌套窗口，核对实际移动的对象。标题栏与关闭按钮重叠时关闭按钮可点。缺脚本时报告回退。核对 `visualBindings.<窗口>.frameDrag`、实际导出的根 LuaBind 配对和客户端拖动结果。

### 3.2 Button / Toggle 悬停提示

旧 KGUI 的 `IniWndBuilder.cpp::AppendTipByKey` 读取通用 `$Tip`，Button 还可有 `$TipDisable`，Toggle 还可有 `$TipChecked` 和 `$TipDisable`。空值和忽略大小写的占位词 `tip` 表示无提示。当前转换器尚无 DX 提示字段的生成路径。

| 源数据 | DX 写入与限制 |
|---|---|
| `OrgTip` 非零的 `$Tip` | 按旧客户端解转义后，填写控件的 `buttonTipsText`，启用 `buttonTipsEnabled`。 |
| 查表的 `$Tip` | 按 `TipTableType` 解析公共或私有表，复用源表、目标基准表和词条核验。写 `buttonTipsTable` 和 `buttonTipsKey`，检查导出 `tips.textRef` 和基础文案。 |
| `ShowTipType` | 旧值 **0 / 1 / 2** 分别对应鼠标旁、跟随鼠标、固定位置。DX 的 `buttonTipsPosition` 对应值为 **1 / 2 / 3**。DX 的 0 表示按方向定位，可另设八方向及偏移。 |
| 状态专用文案、`TipRichText`、`TipBgPath`、`TipBgFrame`、`TipBgAlpha` | DX 每个控件只导出一份 `tips`。旧 Button 优先用禁用专用文案，Toggle 依次尝试禁用专用、选中专用及通用文案。多状态文案或背景不等价时，在报告中逐项保留源字段及差异，避免把单一文案标成完整转换。 |

验收覆盖字面文案、私表词条、三种位置、无 Tip、缺键、禁用或选中时文案不同。用目标 `core/parser/HoverTips.js` 的结果及客户端悬停行为核对。按钮的 `touchDownHideTips` 是点击时的行为，单独保留。

### 3.3 普通按钮多边形命中区

旧 `AreaFile` 指向独立命中位图。KGUI 的 `driver/Graphic/kareatest.h` 先读宽、高两个无符号整数，随后按 `ceil(宽×高/8)` 读数据。像素索引为 `x + y × 宽`，每字节从低位起。转换器目前只把该键列入运行时差异。[现有控件生成](../ini_to_prefab/core.py)

- 仅在实际导出为普通 Button、尺寸有效且源位图可解析时自动提取轮廓。源坐标左上起算，DX 使用按钮矩形左下为原点、两轴 0～1 的坐标。将轮廓存入 `buttonHitPolygon` 的 JSON 字符串并启用 `buttonHitPolygonEnabled`。
- 以 DX `button-hit-area/geometry.js::polygonForStorage` 为准，产出单一无自交轮廓、3～50 点，并复核保留两位小数后的形状。含孔、多岛、极窄部位、坏文件或精简后命中结果显著改变时，保留原始资源引用、矩形回退及原因。按钮显示图片的透明度不能证明源命中范围，Toggle 当前也没有对应的多边形导出入口。
- 用上下不对称轮廓验证纵轴，用边界内外测试点或像素命中对照验证量化结果。核对原生 `Button.hitPolygon`，再在 Creator 重开预制检查轮廓可编辑。

### 3.4 图片跟随全局界面透明度

旧 `Image.CommonAlpha` 默认关闭。开启时，KGUI 的 `KItemImage::GetComponentAlpha` 使用 **全局透明度 × 父级透明度 / 255**。普通的 `Alpha` 仍有自己的局部透明度语义。DX 支持 `cc.Widget.followGlobalUIAlpha`，导出在节点的 `followGlobalUIAlpha` 字段。当前转换器仅在部分图片限制中记录 CommonAlpha。

实现时在真正负责绘图的 Sprite 节点复用或配置 Widget。检查节点精简、父级透明度、装饰子节点以及毛玻璃拆出的绘图节点。只在目标级联与源等价时启用。验收组合至少含源开/关、父级半透明、嵌套节点和全局透明度改变。普通图片与毛玻璃各取一例，检验重复衰减及相邻控件是否被误改。

## 4. 多语言扩展与现有映射回归

**富文本与五表限制。** [hd_localization.py](../ini_to_prefab/hd_localization.py) 已为普通 Text 处理 `$Text`、`OrgText`、`TableType` 及根 `StringTable`，目标 TXT 优先、KBT 后备。现有生成路径把 `cc.Localization` 挂到实际显示的 Label。扩展 RichText 时，先核对源 `RichText` 开关、真实标记和 DX `localization-editor/rich-text.js` 支持的分段、转义、换行及字体样式。验证语义匹配后，在生成逻辑和允许列表中接入 DX 已有的 `cc.RichText`。见[组件允许列表](../ini_to_prefab/planning.py)。输入框、占位文字及无法还原的标记沿用静态文案与告警。

在**最终单个预制**上，按 DX `ConvertFireToJson.js` 统计启用的 Label/RichText 词条及 Button/Toggle 提示所引用的不同表，一张表重复引用只算一次。五张应成功，第六张应在发布前指出超限的表和节点，可让制作人员调整或明确选择静态回退。校验基础文本、`textRef.tablePath/key` 和两种语言下的实际显示。

| 已有映射 | 保留的规则与新增验收重点 |
|---|---|
| Label 字体与 Button 四态字体 | [hd_fonts.py](../ini_to_prefab/hd_fonts.py) 核对方案与颜色、TTF 资源和样式。普通按钮的 `NormalFont/MouseOverFont/MouseDownFont/DisableFont` 绑定唯一可定位的 TTF Label。源有多个文字目标时沿用回退。用公共颜色覆盖、描边阴影、六档预览及重开后的原字号做回归。 |
| Toggle 八张图、五个字体方案 | [hd_toggle_images.py](../ini_to_prefab/hd_toggle_images.py) 已映射选中/未选中各自的常态、悬停、按下、禁用。五项字体来自 `UncheckFont/MouseOverFont/MouseDownFont/DisableFont/CheckFont`。覆盖缺图、初始勾选、禁用、选中常态单独配字，以及旧 ButtonExt 载体。 |
| Button / Toggle 状态特效 | [hd_state_sfx.py](../ini_to_prefab/hd_state_sfx.py) 已绑定 `cc.SFX` 子节点。Button 可配四态，Toggle 属性面板可配选中/未选中各四态。导出结构为 Toggle 预留十槽。旧 INI 两个独立的禁用悬停特效只在与禁用态等价时合并。覆盖同名、缺资源、不同禁用悬停三个反例，并保留独立的点击音效语义。 |
| 跨节点挂靠与尺寸跟随 | [位置依赖](../ini_to_prefab/hd_widget_graph.py)和[尺寸依赖](../ini_to_prefab/hd_size_widget_graph.py)已处理 `AnchorDst/AnchorArgs`、`StretchAnchorDst/StretchAnchorArgs`。回归兄弟、跨分支、父挂子孙、不同位置/尺寸目标、单轴增量和循环回退。用 `MacroSettingPanel` 的装饰跟随、`CoinShop_FaceSave` 的底板跟随验证调整目标尺寸后的结果。 |
| 交互滚动条 | [hd_scrollbars.py](../ini_to_prefab/hd_scrollbars.py) 和[滚动步长](../ini_to_prefab/hd_scroll_motion.py)已有横/竖轨道、交互滑块、固定滑块、方向按钮和滚轮映射。回归拖滑块、点轨道翻页、点箭头与滚轮步长。覆盖 `AutoResizeSlideButton`、`ScrollButtonUp/Down/Left/Right` 和纵向 `SetpSize`（源键拼写），保留旧步数与像素距离不等价的报告。当前生成显式关闭自动隐藏。ScrollView/PageView 的 `innerContainerWidgetNodeId` 由 DX 导出器根据内容引用分配，验收最终引用与节点。 |
| Sprite 实时背景模糊 | 已在实际绘图 Sprite 的 `cc.SpriteExt.bBackgroundBlur` 上处理 `ImageType=16/17/18/19`，分别为普通、九宫、横三宫、纵三宫。复核切片、缺帧回退、背景随场景变化，以及与 CommonAlpha 同时使用时的结果。[毛玻璃导出回归](../tests/test_hd_sliced_blur_export.py) |

**工程工作流。** DX 由 `creator-luacpp-support` 绑定同级引擎、校验 `JX3Native/ui` 目标、编译暂存产物并检查字体依赖。转换器沿用自己的[计划校验](../ini_to_prefab/planning.py)与[发布流程](../ini_to_prefab/publication.py)，验证其生成物能交给 DX。PNG 导出、帧动画表的 XLS/Lua 菜单以及 Inspector 上的颜色和引用管理均由 Creator 提供。兼容这些工具的交付物是可重开、可编辑、可再次导出的预制及资源引用。

## 5. 实施验收

1. 先对当前 DX、仅支持旧字段的 DX 样例和 VK 各跑一次能力检测。对新增能力记录用于判定的引擎、解析器、必要插件或 FBS 证据，沿用 `visual-assets.json` 的 `hdCapabilities` 与输入摘要。找不到等价映射时，在对应节点记录源字段、保留的静态结果和回退原因。
2. 在仓库根目录运行下例，将候选包写入新的临时目录。更换 `$ini` 即可复用在拖动、文字、滚动条等样例上。候选包的 `plan.json` 可核对 `visualBindings` 和 `positioning`，`result.json` 可查转换告警。
3. 示例最后一步用当前 DX 解析器和 FlatBuffers 编译器往返解码。检查每项的目标值、节点路径或 ID，并验证缺失资源、失效引用与版本回退。该脚本模拟 Creator AssetDB，鼠标命中、拖窗、切状态和 GPU 模糊另在客户端验收。
4. 在 Creator 打开生成的预制，用七个插件中相应工具编辑一次，保存并重开。用同一输入重复转换，核对资源 UUID、节点引用、发布报告与 VK 结果。已有专项用例位于 [tests](../tests)，包括 `test_hd_frame_drag`、`test_hd_toggle_fonts`、`test_hd_localization`、`test_hd_widget_size_anchor`、`test_hd_scrollbars` 等。

```powershell
$dx = 'M:/jx3ue/JX3Client/Tools/CocosCreator/project_hd'
$client = 'G:/HD/sword3-products/client'
$ini = Join-Path $client 'ui/Config/Default/LoginPassword.ini'
$run = Join-Path $env:TEMP ('ini-dx-' + [guid]::NewGuid().ToString('N'))
python -m ini_to_prefab.cli auto --ini $ini --client-root $client --imported-font-root "$dx/assets/Fonts" --out-root $run
if ($LASTEXITCODE -ne 0) { throw '隔离转换失败，请查看输出报告' }
$candidate = Join-Path $run ('project/assets/Prefab/' + [IO.Path]::GetFileNameWithoutExtension($ini) + '.prefab')
node tests/verify_hd_export.js $candidate $dx "$run/project/assets"
```

## 实现时可直接查的源码

下表中 `parser/` 相对 DX 的 `project_hd/packages/creator-luacpp-support/core/`，`engine/` 相对 `CocosCreator/`，`Lua/` 相对 DX 的 `JX3Native/ui/`。源客户端的根目录见[源码入口](source-reference.md)。

| 需要确认的行为 | 源码位置 |
|---|---|
| 拖动目标可选范围、LuaBind 配对与实际移动 | DX `parser/DragBindings.js` 的 `prepare`、`appendLuaBind`，以及 `Lua/Framework/UIMgr.lua`、`Lua/Helper/UIHelper.lua` 对 `_dragHandle_` 的绑定。 |
| Toggle 字体字段归属与旧持有者兼容 | DX `parser/FontSchemes.js::stateSource`、`parser/Toggle.js` 与 `engine/cocos2d/core/components/CCToggle.js`。 |
| 提示位置、词条上限和热区精度 | 旧 KGUI `elem/Auxiliary/tipcenter.h`、`driver/buildagent/IniWndBuilder.cpp`、`driver/Graphic/kareatest.h`。DX `parser/HoverTips.js`、`parser/ConvertFireToJson.js`、`project_hd/packages/button-hit-area/geometry.js`。 |
| 图片透明度、模糊与节点级联 | 旧 KGUI `driver/buildagent/decoder.cpp`、`elem/Components/item/itemimage.cpp`。DX `engine/cocos2d/core/components/CCWidget.js`、`parser/Node.js`、`parser/Sprite.js`、`Lua/Framework/UIMgr.lua` 的 `SetHDUIAlpha` 调用。 |

最终字段名称和类型可在 DX 的 `project_hd/packages/creator-luacpp-support/CreatorReader.fbs` 对照。控件状态数量、是否可编辑和运行行为分别以 Inspector、实际导出器和客户端为依据。
