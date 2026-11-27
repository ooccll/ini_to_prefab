# DX 新增 UI 功能接入 INI 转 Prefab

目标为 DX（`CocosCreator/project_hd`，本机 SVN r6191），对照为 VK（`CocosCreator/project`，本机 SVN r2006563）。两者均使用 Creator 2.4.9。转换器按目标引擎、导出器和插件逐项选择已有组件及属性。以下说明适用于 GUI 一键转换和命令行自动转换。其它属性和本机工程位置见[现行属性映射](hd-native-mapping.md)与[源码入口](source-reference.md)。

`result.json` 的 `hdCapabilities` 给出目标工程的探测结果，`visualBindings` 按源节点记录绑定和回退原因。`localizationTables` 按表列出最终预制中引用它的节点。隔离包的 `visual-assets.json` 另有输入文件摘要。自动验证使用本机 DX 导出器和 FlatBuffers 编译器，覆盖范围见[新增功能回归](../tests/test_dx_integration.py)。

## 1. DX 的七个制作工具如何接入

| DX 工具（位于 `project_hd/packages/`） | 转换器的交付内容 | 当前状态 |
|---|---|---|
| 字体方案 `font-scheme-editor` | 将旧字体编号和已验证的样式关联到 Label 或控件状态。在 Creator 中继续维护字体、描边、阴影。 | 支持普通 TTF Label、Button 四态、Toggle 五态，按已安装版本选取字段持有者。 |
| 公共颜色库 `color-library-editor` | 有显式 `FontColor`，且源、目标同名 RGB 一致时，写入字体方案的颜色覆盖。公共颜色的引用查询与修改由插件提供。 | 已有颜色核验和静态回退。 |
| 六档字号 `font-scale-toolbar` | 用生成的 Label 在 −2、−1、0、+1、+2、+3 档检查换行、裁剪、遮挡。关闭后仍以原始字号保存。 | 复用 Creator 工具，无需在转换器生成六份样式。 |
| 多语言字符串表 `localization-editor` | 保留表路径、词条和基础文案，便于在 Creator 中搜索、换绑与维护。 | 支持 Label、可等价转换的 RichText 分段和控件提示，按单个预制联合计数。 |
| 按钮多边形热区 `button-hit-area` | 把普通按钮的独立命中位图转换为 Inspector 可编辑的轮廓。 | 核对两位小数量化后所有源像素中心的命中结果。 |
| 拖动区域 `drag-area-editor` | 生成热区与所属窗口之间的节点引用。 | 已验证根脚本时支持根窗口与嵌套窗口；条件不足时生成矩形热区并告警。 |
| 层级引用定位 `hierarchy-reference-reveal` | 保留正确节点引用，使制作人员可点击字体目标、拖动目标、滚动条等字段，在树中定位。 | 复用 Creator 插件，验收引用经过节点精简、重排和重新保存后仍指向原目标。 |

## 2. 版本探测和字体兼容

Git 基线 `3dedb79` 在本机将 `buttonTouch` 和 `toggleFonts` 误判为假。新版探测兼容 r6191 与旧字段。字体目录核验还识别 Label 导出器的新入口 `labelConfiguration`，使已经匹配的字体编号与公共颜色能继续写入预制。VK 沿用原有转换路径。见[版本探测](../ini_to_prefab/target_creator.py)和[字体目录核验](../ini_to_prefab/hd_fonts.py)。

| 能力 | 转换规则 | 验收字段 |
|---|---|---|
| Button 触摸扩展 | 旧探针在 `Button.js` 中查找 `buttonExt.freedrag`。r6191 改用 `DragBindings.getNativeFreeDrag(buttonExt)`，并兼容读取 `_freedrag` 和 `freedrag`。在 `target_creator.py` 识别新旧读法，把“支持基础触摸扩展”和“能绑定目标拖动”分别判定。 | r6191 上恢复 `buttonTouch=true`。旧 DX 继续生成其支持的触摸字段，VK 保持原有序列化结果。 |
| Toggle 五态字体 | r6191 的 `FontSchemes.stateSource` 优先读取 Toggle，兼容旧 ButtonExt 的有效引用。转换器按目标版本把文字引用和五态写在同一个持有者上。见[字体状态绑定](../ini_to_prefab/hd_controls.py)。 | 导出结果的前四项在 `fontSchemes`，已选常态在 `checkedNormalFontSchemeId`。 |

[拖动热区回归](../tests/test_hd_frame_drag.py)同时覆盖旧触摸字段和真实安装工程。[DX 集成回归](../tests/test_dx_integration.py)还将新 Toggle 和旧 ButtonExt 字体绑定分别交给当前导出器。

## 3. 新增属性映射

### 3.1 窗口拖动目标

[窗口拖动转换](../ini_to_prefab/frame_drag.py)将 `WndFrame.IsCustomDragable` 和 `DragAreaLeft/Top/Width/Height` 转成无贴图的矩形 Button，保留左上偏移、尺寸和前景控件点击优先级。GUI 的“DX 拖窗根脚本（可选）”与 `auto --drag-script` 均可指定目标 `JX3Native/ui` 中已存在、供该窗口使用的 Lua 脚本。重复发布时可复用已有根 LuaBind 的脚本路径。已有变量、动画引用或保留名冲突会报告具体原因。当前转换器不会迁移手工添加的 Lua 变量和动画绑定；这类预制可先用 `--out-root` 输出候选，核对原有绑定。

- 在热区节点保留普通 `cc.Button + cc.ButtonExt`。按当前 DX 序列化契约启用目标模式（`_targetDragMode=1`），关闭自身自由拖动，将 `_N$dragTarget`（导出器兼容旧字段 `dragTarget`）的节点引用指向源窗口。窗口就是预制根时可用默认根。嵌套窗口必须指向对应祖先。参见 DX 的 `CCButtonExt.js` 和 `core/parser/DragBindings.js`。
- 绑定目标时，DX 要求独立导出的预制根有且只有一个带有效 `scriptPath` 的 `cc.LuaBind`。缺失绑定、导出时路径失效或保留变量名冲突时，保留热区并记录原因。DX 导出器生成 `_dragHandle_N`、`_dragTarget_N`、`_dragCount`，客户端加载时自动绑定。
- 分别拖动根窗口和嵌套窗口，核对实际移动的对象。标题栏与关闭按钮重叠时关闭按钮可点。缺脚本时报告回退。核对 `visualBindings.<窗口>.frameDrag`、实际导出的根 LuaBind 配对和客户端拖动结果。

### 3.2 Button / Toggle 悬停提示

旧 KGUI 的 `IniWndBuilder.cpp::AppendTipByKey` 读取通用 `$Tip`，Button 还可有 `$TipDisable`，Toggle 还可有 `$TipChecked` 和 `$TipDisable`。空值和忽略大小写的占位词 `tip` 表示无提示。转换器按初始禁用、勾选状态选择有效文案并映射位置，状态或外观差异逐项记录在 `hoverTips.differences`。详见[提示转换](../ini_to_prefab/hd_tips.py)。

| 源数据 | DX 写入与限制 |
|---|---|
| `OrgTip` 非零的 `$Tip` | 按旧客户端解转义后，填写控件的 `buttonTipsText`，启用 `buttonTipsEnabled`。 |
| 查表的 `$Tip` | 按 `TipTableType` 解析公共或私有表，复用源表、目标基准表和词条核验。写 `buttonTipsTable` 和 `buttonTipsKey`，检查导出 `tips.textRef` 和基础文案。 |
| `ShowTipType` | 旧值 **0 / 1 / 2** 分别对应鼠标旁、跟随鼠标、固定位置。DX 的 `buttonTipsPosition` 对应值为 **1 / 2 / 3**。DX 的 0 表示按方向定位，可另设八方向及偏移。 |
| 状态专用文案、`TipRichText`、`TipBgPath`、`TipBgFrame`、`TipBgAlpha` | DX 每个控件只导出一份 `tips`。旧 Button 优先用禁用专用文案，Toggle 依次尝试禁用专用、选中专用及通用文案。多状态文案或背景不等价时，在报告中逐项保留源字段及差异，避免把单一文案标成完整转换。 |

验收覆盖字面文案、私表词条、三种位置、无 Tip、缺键、禁用或选中时文案不同。用目标 `core/parser/HoverTips.js` 的结果及客户端悬停行为核对。按钮的 `touchDownHideTips` 是点击时的行为，单独保留。

### 3.3 普通按钮多边形命中区

旧 `AreaFile` 指向独立命中位图。KGUI 的 `driver/Graphic/kareatest.h` 先读宽、高两个无符号整数，随后按 `ceil(宽×高/8)` 读数据。像素索引为 `x + y × 宽`，每字节从低位起。[热区转换](../ini_to_prefab/hd_hit_area.py)沿像素边界构造轮廓，量化、检查自交并逐行比对源命中。失败时 `hd_hit_area_rectangular` 会列出资源路径和原因。

- 仅在实际导出为普通 Button、尺寸有效且源位图可解析时自动提取轮廓。源坐标左上起算，DX 使用按钮矩形左下为原点、两轴 0～1 的坐标。将轮廓存入 `buttonHitPolygon` 的 JSON 字符串并启用 `buttonHitPolygonEnabled`。
- 以 DX `button-hit-area/geometry.js::polygonForStorage` 为准，产出单一无自交轮廓、3～50 点，并复核保留两位小数后的形状。含孔、多岛、极窄部位、坏文件或精简后命中结果显著改变时，保留原始资源引用、矩形回退及原因。按钮显示图片的透明度不能证明源命中范围，Toggle 当前也没有对应的多边形导出入口。
- 用上下不对称轮廓验证纵轴，用边界内外测试点或像素命中对照验证量化结果。核对原生 `Button.hitPolygon`，再在 Creator 重开预制检查轮廓可编辑。

### 3.4 图片跟随全局界面透明度

旧 `Image.CommonAlpha` 默认关闭。开启时，KGUI 的 `KItemImage::GetComponentAlpha` 使用 **全局透明度 × 父级透明度 / 255**。转换器在实际绘图节点启用 `cc.Widget.followGlobalUIAlpha`，保留祖先透明度，并将图片自身的局部透明度恢复为 255。无绘图帧或级联影响其它子节点时记录 `hd_common_alpha_static`。见[透明度映射](../ini_to_prefab/hd_alpha.py)。

实现时在真正负责绘图的 Sprite 节点复用或配置 Widget。检查节点精简、父级透明度、装饰子节点以及毛玻璃拆出的绘图节点。只在目标级联与源等价时启用。验收组合至少含源开/关、父级半透明、嵌套节点和全局透明度改变。普通图片与毛玻璃各取一例，检验重复衰减及相邻控件是否被误改。

## 4. 多语言扩展与现有映射回归

**富文本与五表限制。** [词条解析](../ini_to_prefab/hd_localization.py)处理公共表、根节点私表以及目标 TXT 优先、KBT 后备的规则。普通文字绑定到实际显示的 Label；启用富文本且词条包含可验证的 `<text>…</text>` 分段时，生成 `cc.RichText + cc.Localization`。支持分段文字、换行、引号、`<KEY …>` 和可用同一 TTF 表达的字号与颜色。分段含未知属性、不匹配的字体、描边或阴影时保留静态文字并告警。输入框和占位文字沿用静态文案。见[富文本映射](../ini_to_prefab/hd_rich_text.py)。

在**最终单个预制**上，按 DX `ConvertFireToJson.js` 统计启用的 Label/RichText 词条及 Button/Toggle 提示所引用的不同表，同一张表只计一次。使用五张表可通过校验；第六张会在生成或发布前停止，并列出表名及其引用节点。制作人员可据此合并表或将相应源文案改为字面文本。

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
