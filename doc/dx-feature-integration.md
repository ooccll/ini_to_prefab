# DX 新增 UI 功能接入 INI 转 Prefab

目标为 DX（`CocosCreator/project_hd`），对照为 VK（`CocosCreator/project`）。两者均使用 Creator 2.4.9。基础组件核验版本为 SVN r6503，后续功能的版本见各节。转换器按目标引擎、导出器和插件逐项选择已有组件及属性。以下说明适用于 GUI 一键转换和命令行自动转换。其它属性和本机工程位置见[现行属性映射](hd-native-mapping.md)与[源码入口](source-reference.md)。

`result.json` 的 `hdCapabilities` 给出目标工程的探测结果，`visualBindings` 按源节点记录绑定和回退原因。`localizationTables` 按表列出最终预制中引用它的节点。隔离包的 `visual-assets.json` 另有输入文件摘要。自动验证使用本机 DX 导出器和 FlatBuffers 编译器，覆盖范围见[新增功能回归](../tests/test_dx_integration.py)。

## 1. DX 的七个制作工具如何接入

| DX 工具（位于 `project_hd/packages/`） | 转换器的交付内容 | 当前状态 |
|---|---|---|
| 字体方案 `font-scheme-editor` | 将旧字体编号和已验证的样式关联到 Label 或控件状态。在 Creator 中继续维护字体、描边、阴影。 | 支持普通 TTF Label、Button 四态、Toggle 五态，按已安装版本选取字段持有者。 |
| 公共颜色库 `color-library-editor` | 有显式 `FontColor`，且源、目标同名 RGB 一致时，写入字体方案的颜色覆盖。公共颜色的引用查询与修改由插件提供。 | 已有颜色核验和静态回退。 |
| 六档字号 `font-scale-toolbar` | 用生成的 Label 在 −2、−1、0、+1、+2、+3 档检查换行、裁剪、遮挡。关闭后仍以原始字号保存。 | 复用 Creator 工具，无需在转换器生成六份样式。 |
| 多语言字符串表 `localization-editor` | 保留表路径、词条和基础文案，便于在 Creator 中搜索、换绑与维护。 | 支持 Label、可等价转换的 RichText 分段和控件提示，按单个预制联合计数。 |
| 按钮多边形热区 `button-hit-area` | 把普通按钮的独立命中位图转换为 Inspector 可编辑的轮廓。 | 核对两位小数量化后所有源像素中心的命中结果。 |
| 拖动区域 `drag-area-editor` | 根据 INI 生成普通 Button 热区并添加 **Button Target Drag**。 | 每个热区的拖动目标都显式指向当前预制根。 |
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

[窗口拖动转换](../ini_to_prefab/frame_drag.py)为启用 `IsCustomDragable` 且拖动矩形宽高有效的 `WndFrame` 生成一个无贴图的子节点。`DragAreaLeft/Top` 决定它与窗口左上角的距离，`DragAreaWidth/Height` 决定它的尺寸。热区位于现有控件下层，重叠的关闭按钮优先接收点击。

- 普通 `cc.Button` 节点上挂 `cc.ButtonTargetDrag`，将其 `dragTarget` 写为当前 Prefab 的根节点引用。嵌套窗口的热区保留在原窗口内，拖动的仍是整份预制的根。
- `visualBindings.<窗口>.frameDrag` 记录原始矩形、热区名和有效目标。仅提供旧 ButtonExt 拖动字段的引擎会保留矩形并记录 `frame_drag_target_unavailable`。
- r6503 游戏导出器要求预制根恰有一个 `cc.LuaBind`，且 `scriptPath` 指向该界面的脚本。转换报告通过 `frame_drag_export_requires_lua_bind` 提示此条件。制作人员配置该绑定后，DX 导出器会生成热区和根节点的 Lua 引用。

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
- 哑窗口按钮的直属 Handle 勾选「鼠标事件区域」时，优先使用 Handle 热区。按钮自身的 `AreaFile` 保留在报告中，详见[普通按钮](hd-native-mapping.md#普通按钮)。
- 以 DX `button-hit-area/geometry.js::polygonForStorage` 为准，产出单一无自交轮廓、3～50 点，并复核保留两位小数后的形状。含孔、多岛、极窄部位、坏文件或精简后命中结果显著改变时，保留原始资源引用、矩形回退及原因。按钮显示图片的透明度不能证明源命中范围，Toggle 当前也没有对应的多边形导出入口。
- 用上下不对称轮廓验证纵轴，用边界内外测试点或像素命中对照验证量化结果。核对原生 `Button.hitPolygon`，再在 Creator 重开预制检查轮廓可编辑。

### 3.4 图片跟随全局界面透明度

INI 的图片选项「通用透明度」对应 `Image.CommonAlpha`，默认关闭。开启时，KGUI 使用 **全局透明度 × 父级透明度 / 255**。DX r6503 在实际绘图的 Sprite 节点挂 **Follow Global UI Alpha**（`cc.FollowGlobalUIAlpha`），图片自身的局部透明度恢复为 255，祖先透明度继续参与级联。毛玻璃或带交互的图片如有独立绘图子节点，标记随 Sprite 放在该子节点。[透明度映射](../ini_to_prefab/hd_alpha.py)

`visualBindings.<图片>.globalAlpha.component` 记录使用的组件。仅旧版 DX 引擎和导出器均支持 Widget 的透明度字段时，才沿用该字段。无绘图帧、目标缺少支持或无法隔离对其它子节点的影响时，报告记录 `hd_common_alpha_static`。

### 3.5 Button / Toggle 悬停序列帧

支持此功能的 DX 工程会在 `cc.Button` 或 `cc.Toggle` 的 **HoverFrameAnim** 中自动填写图集、动画组、播放次数和速度。Button 读取 `MouseOverGroup`。Toggle 读取 `UnCheckedAndEnableWhenMouseOver` 和 `CheckedAndEnableWhenMouseOver`，两种状态共用源帧序列和间隔时可写入 DX 的单个动画槽。缺省组号按旧端规则使用 0。

转换器核对 UITex 的帧顺序与目标图集按数字后缀排序后的完整动画组。旧端在悬停期间循环播放，播放次数写为 `-1`。帧间隔一致时，速度按 `1000 / (30 × 帧间隔毫秒数)` 计算。目标版本缺少悬停动画、图集缺帧、动画组不一致或帧间隔不等时沿用静态贴图，告警 `hd_hover_frame_anim_static` 记录原因。`visualBindings.<控件>.hoverFrameAnim` 保留源组和帧间隔，成功时还记录实际绑定的图集和动画组。

由 Lua 播放的独立子节点动画继续沿用 `Animate` 的转换流程。例如登录界面的 `PlayBtnAnimate` 同时控制子动画与文字显隐，属于独立的脚本交互。

### 3.6 Label 省略号与 Tips 全显

支持这两个开关的 DX 目标会为有可导出字体的横排单行固定框写入 `cc.Label._autoEtc`、`_autoTip`，使用 `Clamp` 并关闭换行。固定框内的 `AutoTip=1` 按旧端优先级覆盖 `ShowAll`，DX 的 Tips 自带省略行为。仅开 `AutoEtc` 时沿用 `ShowAll` 的全显优先级。Prefab 和游戏导出均保留全文及已有词条引用。制作面板复用已有 `cc.LabelExt`。

`visualBindings.<文字>.labelOverflow` 记录源设置与映射结果。缺少目标能力或字体、自动大小、非正宽高、换行、竖排、富文本等情况保留原有转换结果，并记录 `hd_label_overflow_static`。如果公告滚动布局已经接管换行，优先保留滚动布局。

### 3.7 Label 竖排和多行全显

竖排从 `Vertical` 或源字体定义判断，`VertLtoR` 控制列方向，`FontSpacing` 和 `RowSpacing` 分别控制列内字距和列距。字段写入已有的 `cc.Label`，制作面板由 `cc.LabelExt` 提供。固定框裁剪用 `Clamp`，`MultiLine` 控制是否换列。显式 `AutoSize` 的竖排或多行全显文字使用 `None`，按原有显式换行测量尺寸。

横排单行普通文字同时声明 `AutoSize=1` 和 `ShowAll=0` 时，旧端先按文本测量尺寸。DX 使用 `cc.Label` 的 `None` 保持该行为，例如 `LoginRename.ini` 的两条改名提示。转换报告在 `labelAutoSize` 记录此映射。多行宽度、父布局、挂靠、交互热区及富文本约束仍按原规则处理。

固定边长的 `ShowAll=1`、`MultiLine=1` 文字在可独立调整尺寸时保留源换行限制。横排使用 `ResizeHeight` 固定宽度、自动增高，竖排使用 `ResizeWidth` 固定高度、自动扩宽。由父级 Wrap 拆行的文字按 §3.13 转换。

父级 Layout、同排子项、锚点或子节点依赖原文字框时，横排沿用先前的转换结果，竖排用 `Clamp` 保留原框和换列。竖排裁剪使用 DX 的字形度量和标点规则，负间距使用 DX 支持的零值。边界条件与无法等价的源设置写入 `visualBindings.<文字>.labelWritingMode` 和 `hd_label_writing_mode_partial`。

### 3.8 RichText 尺寸模式

DX r6763 和 r6770 的 RichText 面板沿用 `cc.RichText._N$maxWidth`，游戏导出器读取同一字段。转换器按源排版为已核验的富文本词条选择尺寸模式，兼容已有该字段的 DX 导出器。

| 源文字 | DX 尺寸模式 |
|---|---|
| 横排文字启用 `AutoSize`，省略宽高和 `AutoSize` 而沿用旧端默认自动大小，或单行文字可自然显示 | `NONE`，写 `maxWidth=0`。保留富文本的显式换行。 |
| 横排多行、源宽有效，且源高小于一像素而触发自动增高，或 `ShowAll=1` 且原框无尺寸依赖 | `RESIZE_HEIGHT`，使用转换时源矩形的宽度。 |
| 固定框裁剪、省略号、Tips 全显、`MlAutoAdj`，或父级布局、子节点和锚点依赖原文字框 | 保留原矩形。已核验的文案降为静态 Label，正宽高使用 `Clamp` 并保留多行换行开关。 |

`visualBindings.<文字>.richTextSize` 记录尺寸模式和原始属性，`hd_rich_text_size_static` 给出静态回退原因。回退时原始词条路径、键和富文本内容保留在 `visualBindings.<文字>.localization`。普通 Label 和 VK 沿用各自的转换规则。见[富文本尺寸判定](../ini_to_prefab/hd_rich_text.py)与[DX 导出回归](../tests/test_dx_integration.py)。

### 3.9 Layout 居中和平均分布

DX r6800 为已有的 `cc.Layout` 加入横向、纵向 `CENTER` 和两轴 `SPACE_AROUND`。转换器检查目标引擎、普通 Layout 与 ScrollView 导出器和 FlatBuffers 字段，探测结果见 `hdCapabilities.layoutArrangement`。

本节描述 Grid 和线性布局。固定尺寸 Handle 的映射见[自动换行规则](#313-wrap-自动换行)。

| 源布局 | 写入 Prefab |
|---|---|
| [WndContainer](#WndContainer) 的整组居中 | 单行或单列使用 DX 的主轴居中，多行或多列按整组尺寸计算主轴留白。跨轴可直接使用 DX 居中。 |
| 固定尺寸、正向排列的 `FlexHandle` 或 `WndFlexContainer` | `JustifyContent=0` 从起点排列，`1` 设置主轴方向为 CENTER，`4` 设置主轴间距模式为 SPACE_AROUND。横排对应 X，竖排对应 Y，基础间距为零。四边 `FlexPadding` 写入父 Layout。 |

`FlexDirection=2` 表示横排，`0` 表示竖排。`Wrap=0` 生成 Horizontal 或 Vertical，直属子项使用已有的 Widget 固定交叉轴的上边或左边，偏移取对应的父内边距。`Wrap=1` 或省略时按主轴设置 Grid 的 Start Axis，即使初始内容只占一行。以上映射要求 `AlignItems` 和 `AlignContent` 均为起点对齐。

单行子项的 Widget 在 Creator 中使用 ALWAYS。现有 DX 导出器会保留对齐边和内边距，并固定写出 `isAlignOnce=true`。游戏中父子高度或宽度变化后的交叉轴刷新取决于客户端实现。

通常使用 `Resize Mode=NONE`。单行、没有子项外边距且所有直属子项都能证明等分时，可用 `CHILDREN`。转换器核对包括初始隐藏项在内的固定尺寸 Image、Box、普通 Handle、WndWindow、WndButton 和 WndCheckBox。各项的有效 FlexBasis 相同且大于零，FlexGrow 和 FlexShrink 各自相同且均至少为 1。旧端忽略的零基准使用 INI 的原始宽或高。自动尺寸、尺寸限制、宽高比及独立挂靠会使等分判定回退。可见项还要通过源矩形两端的半像素核对。运行时追加的子项也须遵循同一尺寸规则。

Grid 和线性布局按目标组件能力处理对齐、均分和逐项伸缩。显式 Scroll 布局设置优先。[居中映射](../ini_to_prefab/hd_layout_arrangement.py) · [Flex 映射](../ini_to_prefab/flex_layout.py)

转换报告按目标工程配置和捆绑预览器的已验证能力核对 DX 居中、均分和单元格边距。暂存包使用目标工程的 HD 配置进行预览。`layoutRefresh.dxLayouts` 记录刷新后的容器尺寸，以及可见直属子项相对容器左上角的位置和尺寸。相邻子项在水平方向有交集时，`gapFromPreviousBottom` 为后一项顶边减前一项底边。默认预览配置或缺少对应能力的版本仍在 `skipped` 列出原因。游戏内的动态显隐及换行需要单独实机验证。

CLI 保存的转换计划包含工具哈希，升级预览器后需要重新生成计划。GUI 一键转换会自动生成新计划。

#### WndContainer

`ContainerType=1/2/3/4` 都生成 `cc.Layout`，依次从左上、左下、右上、右下起排。`Column=1` 先排列，其余默认先排行。类型为 0 或缺省时保留手工定位。普通窗口容器使用 Grid 和 `ResizeMode=NONE`，不套用 Handle 的 `AutoSize` 规则。显式指定的滚动方向仍优先。

旧端只排列可见的直属窗口。DX 的 Grid 和 Wrap 都会排列所有激活的直属子节点。`LayoutExt.fadeInIngoreList` 只影响淡入，`ignoreLayoutBottom` 仅处理竖排末项，`LayoutCellMargin` 只设置边距。遇到直属 Handle 等非窗口节点时，保留原容器和装饰子树，将窗口按原顺序移入与原容器等大的 `Layout` 子节点。重名时追加下划线。即使暂时没有窗口，也会保留可插入窗口的排版层。纯窗口容器直接挂 Grid。普通节点还需同时导出 Mask 时，单独分层保留裁剪。

转换报告的 `visualBindings[容器名].windowLayout` 记录排版层、装饰节点和窗口的新相对路径。原窗口保留源身份。业务脚本中的路径查找、父节点判断和动态增删需要按新层级处理。DX 导出 ScrollView 时会展开 content，原 content 仍是 Creator 的滚动引用，游戏中按展开后的子节点查找。

在 `LoginCustomRole.ini` 中，`WndContainer_RouteSelect` 保留 `Handle_RouteSelect`，两项心法进入 `Layout`。310 像素宽的容器显示两个 112 像素的选项时，左边距为 43。隐藏第二项后，DX 水平居中将左边距调整为 99。

`WndContainer_School` 保留 `Handle_Hot`、裁剪和滚动引用。260 像素宽的区域每行可放两个 87 像素的窗口。两边各留 43 像素并按行左对齐，纵向使用 DX 整组居中。这样末行只剩一项时仍与第一列对齐。DX 的主轴居中会逐行计算，Wrap 也如此。如果整个列表缩到只剩一项、容器改宽或单元格尺寸变化，固定留白可能需要调整。此类差异记录为 `wnd_container_layout_partial`，保留 Layout。详见[窗口容器转换](../ini_to_prefab/wnd_container.py)。

#### WndFlexContainer

旧端 `KWndFlexContainer` 只排列可见的直属子窗口。转换时，Grid、Wrap 和线性布局的边距、伸缩及首帧位置校验都只统计子窗口。若容器有直属 Handle，原节点保留背景、锚点及裁剪，工具增加一个名为 `Layout` 的子节点，按原顺序移入窗口并挂上 `cc.Layout`。初始隐藏的窗口仍在该层，显示后参与排版。没有装饰和独立裁剪需求时沿用原层级。显式滚动布局优先，未通过布局校验的容器保留静态结构。

固定大小的排版层用四边距为零的 `cc.Widget` 跟随原窗口。开启 `AutoLength` 时，排版层只沿主轴拉伸，外层用 Widget 跟随排版层计算出的高度或宽度，增长时固定上边或左边。若目标不支持尺寸跟随或外层已有其它尺寸目标，分层自动长度保留静态结果并告警。

以 `BaseClassWnd/SearchWnd.ini` 为例，`Wnd_Search_Logs` 的直属子节点为 `Handle_Search_MLog` 和 `Layout`。图标、输入框和清除按钮的路径增加一层 `Layout/`。同名冲突时排版层名称追加下划线，实际路径见转换报告的 `wnd_container_layout_layer.targetPaths`。动态创建子窗口、按路径查找或判断父节点时要使用新层级。

横向、起点排列、允许换行的固定容器中，若当前全部窗口可见且同排，只有一个子窗口设置有效的 `FlexGrow` 和 `FlexShrink`（均至少为 1），工具核对其它固定宽度、内外边距和源布局矩形。吻合时使用仅跟随宽度的 Widget，位置由 Layout 控制。

| 搜索框 | 排版方式 | 清除按钮显示时的输入框宽度 | 保持初始单行的最小宽度 |
| --- | --- | --- | --- |
| `Wnd_Search_Logs` | Grid，左上起排 | 190 − 28 − (5 + 16 + 4) = 137 | 155 |
| `Wnd_Search_Logs_J` | Wrap，整组垂直居中 | 192 − 28 − (6 + 16) = 142 | 164 |

`hd_flex_fill_partial` 记录伸缩项、初始宽度偏移、单行宽度下限及源字段。Widget 的宽度偏移是常量。上例隐藏清除按钮后，业务脚本需将输入框的 `sizeAnchorWidthOffset` 改为 `-28`，显示时恢复为 `-53` 或 `-50`。子项改宽、增删或容器缩窄到需要换行时也须重新计算。工具不生成业务脚本。

### 3.10 Flex 子项的四边外边距

DX r6951 的 `cc.LayoutCellMargin` 可设置 Layout 直属子节点的四边外边距。目标引擎注册并消费该组件、导出器和 FlatBuffers 支持 `layoutMargin` 时，`hdCapabilities.layoutCellMargin` 为 `true`。GUI 一键转换和 CLI 计划生成使用同一能力。使用旧计划时，重新准备目标工程能力并生成转换计划即可应用新映射。

固定尺寸、正向换行的 `FlexHandle` 和 `WndFlexContainer` 可以把 `FlexMarginLeft/Top/Right/Bottom` 映射到参与 Grid 的直属子节点。起点排列和主轴居中均按含四边外边距的尺寸换行或换列。选择居中时，每行或每列独立居中。转换时以源快照核对活动子项的位置，允许旧端 Yoga 造成的半像素取整差。初始隐藏项保留组件，显示后参与排版。原有横向起点 Grid 继续支持子项的显式 Widget 尺寸跟随。

`visualBindings.<容器>.layoutCellMargin` 记录四边源值、目标值与首次重排的最大偏移。旧端负外边距表示自动边距。DX 的任一可见子项有有效外边距时，会关闭整个 Layout 的 SPACE_AROUND。自动边距、外边距与 SPACE_AROUND 组合、带边距的单行列表、独立位置约束或边距快照无法吻合时保留静态布局。`container_mapping_requires_decision` 按需记录 `childMargins` 和 `childSizing`。旧 DX 和 VK 沿用原有回退。动态模板独立导出时，根节点的边距缺少父 Layout，报告保留该源值。DX 对嵌套 Prefab 的实例覆盖仍取模板边距。

`node tests/verify_layout_cell_margin.js` 使用目标 DX 的实际 Layout 和 Widget 模块验证四边、换行、显隐和尺寸变化。`python -m pytest -q tests/test_dx_integration.py -k cell_margin` 验证两类容器的一键转换和 FlatBuffers 往返。 [Flex 映射](../ini_to_prefab/flex_layout.py) · [导出回归](../tests/test_dx_integration.py)

`python -m pytest -q tests/test_dx_integration.py -k prop_rows` 从 INI 生成道具行、正文行、按钮区和背景。首次刷新后两行分别为 500 × 45 和 500 × 50，顶距与后续间距依次为 28、12、18，外层高 181，背景高 201。

### 3.11 Widget 全屏挂靠与尺寸跟随

DX r7137 为现有 `cc.Widget` 增加两个独立的全屏目标。转换器分别核验引擎、节点导出器与 FlatBuffers 定义，结果记录在 `hdCapabilities.widgetFullscreenPosition` 和 `widgetFullscreenSize`。

| INI 声明 | 写入 Prefab | 转换报告 |
|---|---|---|
| `AnchorDst=client` 且位置挂靠有效 | `_N$targetType=1`，清空节点目标，按 `AnchorArgs` 写边距，使用 `ALWAYS` | `positioning.nodes[].mode=widget_fullscreen` |
| `StretchAnchorDst=client` 且至少启用一个轴 | `_N$sizeAnchorTargetType=1`，清空尺寸节点目标，按 `StretchAnchorArgs` 写宽高开关与增量 | `positioning.nodes[].sizeAnchor.targetType=Fullscreen` |

主界面根显式声明有效的客户区挂靠时也可使用全屏。提取为独立 Prefab 的动态模板根保留实例定位。静态文件保留源初始几何，Creator 引擎在节点挂入场景后按实际视口刷新，制作器预制预览使用 1280×960。转换器的静态预览在 `layoutRefresh.skipped` 标记需要视口的节点。旧版 DX 和 VK 沿用既有回退。

**普通窗口的不同锚点。** KGUI 的 `InitRawWndWindow` 直接读取宽高。普通 `WndWindow` 上残留的 `AutoSize=1` 不会改变声明尺寸。源锚点和目标锚点不同时，转换器仍要求对应轴的实际尺寸与声明一致，且该轴没有尺寸跟随。例如 `LoginCustomRole/Wnd_BodySelect` 宽 249、高 83，`BOTTOMCENTER,RIGHTCENTER,-146,310` 换算为全屏右侧垂直居中，`right=21.5`、`verticalCenter=-268.5`。图片、文字和 Handle 沿用各自的自适应限制。

**全屏界面的左上偏移。** DX 裸预制的屏幕原点在左下角，预制根节点的中心也可能落在原点。对于挂在外部层、不可移动、未挂靠的 `DummyWnd=1` 顶层框架，只有直属子节点已成功挂靠客户区四个角时，才检查其余直属普通窗口。若窗口有明确的非负 `Left/Top`、尺寸非零、无位置或尺寸锚点，且按父级左上定位会完全落在屏幕左侧或下方，转换器将原有左上偏移改为相对全屏，并记录 `hd_frame_offset_fullscreen`。独立模板根不采用此规则。

`LoginCustomRole` 保留 3000×1900 的根尺寸和原层级。`Wnd_CombatType` 在 1280×960 与 1920×1080 下都距屏幕左边 42、上边 66。根节点在游戏内的尺寸和位置仍由业务脚本控制。

回归覆盖全屏位置搭配节点尺寸、节点位置搭配全屏尺寸、两个目标均为全屏、单轴跟随及旧版回退，通过实际 DX 导出器和 FlatBuffers 解码核对目标类型和引用。r7137 的 `parser/Widget.js` 在游戏产物中固定写入 `isAlignOnce=true`。游戏内切换分辨率时的刷新由原生客户端处理，需在对应客户端版本验证。[Widget 导出回归](../tests/test_hd_widget_size_anchor.py)

### 3.12 Flex 内容自动长度

`AutoLength=1` 控制 Flex 的交叉轴。行方向按内容增高，列方向按内容增宽。转换器核对 INI 默认值、源容器尺寸和直属子项矩形，再写入 DX 原生 `cc.Layout` 的 `Grid + CONTAINER`。负内边距按旧端 Yoga 规则取零。高度从上边缘变化，宽度从左边缘变化。普通单行 `HandleType=3` 另按 Item 的 `AutoSize` 规则判断，省略宽、高和 `AutoSize` 时等同于显式开启。

支持 `FlexHandle`、`WndFlexContainer` 以及布局可独立确定的 `WndList`、`WndTreeList`。多层树的展开关系、树节点专用缩进、增长轴的尺寸挂靠、滚动内容接管、逐项伸缩及无法匹配源矩形的配置保留静态结果，原因写入 `container_mapping_requires_decision`。列表的选择和数据绑定仍需由业务实现。

`MessageBox_Prop.ini` 的外层 `WndFlexContainer_Msg` 通过 `AutoLength=1` 声明自动增高，生成 `Grid + CONTAINER`。`Handle_Message` 声明 500 × 50、`HAlign=1` 和 1 像素行距，生成 `Wrap + NONE`。即使初始为空，运行时也可按原有行距和对齐方式追加内容。子窗口依据 INI 的 `StretchAnchorDst` 跟随直属 Handle。窗口快照仍为零高度时，工具核对 Handle 的静态尺寸来源；报告 `hd_size_widget_initial_mismatch` 记录窗口与目标的尺寸。

普通布局只使用 INI 静态声明和引擎默认值。消息框脚本的正文测高、天气提示脚本设置的底边间距和面板高度均留给目标业务逻辑。滚动框的 Lua 绑定单独用于已支持的滚动结构和步长转换，见[登录公告滚动示例](hd-native-mapping.md#由-lua-联动的公告滚动框)。

已有正文的 `MessageBox_SkipAnimation.ini` 使用 INI 声明的 Handle 尺寸。转换器核对 `Wnd_Msg` 和其直属 `Handle_Message` 的尺寸后，把宽高跟随交给 Widget，把子窗口位置交给外层 Flex 的自动增高 Grid。占位窗口按源显隐参与重排。外层居中 Grid 的单个子项超出容器 1 像素时，DX 从起始边排版，报告 `hd_layout_initial_offset` 记录与源位置的差异。

`layoutRefresh.textRowGaps` 对照默认源快照与 Prefab 静态刷新结果，检查固定高容器中的自动增高文字和后续可见行。每侧记录容器高、正文高、正文越出容器底部的距离、容器到下一行的间距和正文到下一行的间距。间距为负表示下一行在正文底边之前开始。两侧分开测量，缺少可比矩形时该侧为 `null`。越界或负间距会产生 `text_row_overflow` 告警。Skip 默认正文为 92 高，所在容器为 70 高，说明行离容器 5 像素，离正文底边为 −17 像素。

自动长度容器直接使用源子项参与布局。Grid 在没有活动子项时跳过布局刷新，容器保留当前尺寸，子项重新激活后继续随内容调整。`visualBindings.<容器>.layoutArrangement` 记录增长轴、源字段和初始几何偏差。

`Wrap=0` 只在 INI 可证明现有子项始终属于同一行或列时启用。单个子项可以超出主轴；多项须计入全部初始隐藏项和主轴外边距，确认固定尺寸之和能放下。其余情况保留旧端单行或单列的初始矩形。报告的 `singleBandChildren` 列出据以判定的子项；运行时追加子项或修改多个子项的主轴尺寸，需要重新核对这项条件。

在 `FiltersCommon.ini` 的筛选布局上，旧端 INI 布局探针、DX Creator Layout 和 KMUI 原生运行时在至少一项可见时测得相同的换行高度。两个 130×24 的选项各有 4 像素右边距和 8 像素底边距，宽 268 时高 32，宽 267 时高 64，隐藏一项回到 32。KMUI 中第二项相对第一项的坐标从 (134, 0) 变为 (0, -32)。列向父容器在子项溢出后仍保持 81 像素高，内容宽 260 时容器宽 260。原生验证保留了筛选布局的 Layout、Widget 和外边距，另用完整生成的列表和同级树列表 Prefab 核对了显隐恢复。

整页验收还涉及独立的拖动与滚动条配置。HD 导出器要求拖动目标的预制根绑定脚本；在隔离副本中关闭拖动后，改动前后的整页均在 KMUI 创建 `WndScroll_Options` 的滚动条时失败。上述测量覆盖布局子树。

### 3.13 Wrap 自动换行

转换器直接使用 DX r7794 的 `cc.Layout.Type.WRAP = 4` 和 TTF、BMFont 行内排版。报告中的 `layoutWrap`、`layoutWrapTTF`、`layoutWrapBMFont` 固定为真，表示项目约定，转换时不再扫描源码探测这三项能力。旧报告即使缺少这些标记或将它们设为假，也不会关闭 Wrap。

固定尺寸的 `HandleType=3` 使用 `Wrap + NONE`。例如 `FurnitureSetCollect.ini` 中的 `Handle_Label` 宽 165，三个子项宽度依次为 25、50、56。整行靠右后，三个起点分别为 34、59、109，子项顺序不变。

| INI | Prefab 字段 | 取值 |
|---|---|---|
| `HAlign` | `_N$horizontalDirection` | 左、中、右依次写 0、2、1，每行单独计算剩余宽度 |
| `VAlign` | `_wrapItemVerticalAlign` | 同行上、中、下依次写 0、1、2。缺省显式写 0 |
| `ContentVAlign` | `_N$verticalDirection` | 整组上、中、下依次写 1、2、0 |
| `RowReverse` | `_wrapRowReverse` | 正向写 0，自下向上换行写 1。避免 DX 缺省值 −1 将换行方向与整组对齐联动 |
| `RowSpacing` | `_N$spacingY` | 只在相邻行之间加入，同行间距为 0 |

**行内文字。** KGUI 在自动换行 Handle 内按 `Text.RichText` 判断文字是否参与行内拆分，缺省开启，即使没有写 `MultiLine` 也生效。可行内排版的横排纯文字具有可识别的字体时，保留原节点与本地化引用，写 `cc.Label + Overflow.NONE`，由 Wrap 根据剩余宽度拆行。有可靠度量时，文字行高取源字高。缺少分行度量时保留 Label 行高，由引擎测量文字。BMFont 通过 Label 的 `_spacingX` 导出 `bitmapSpacingX`。TTF 的额外字间距无法等价测量时记录 `hd_wrap_ttf_spacing`。空行内 Label 不占空间。固定尺寸的 `RichText=0` 使用独立的 Clamp 文字框，可能裁剪全显内容时记录告警。

**行内多行文本的初始属性。** 横排文字声明正宽高、`MultiLine=1`、`AutoSize=0`、`ShowAll=1` 时，Prefab 保留声明宽高并开启 Label 的多行开关。声明宽高后未写 `AutoSize` 等效于 0，未写 `ShowAll` 等效于 1。锚点 Y 按 `VAlign` 的顶、中、底分别写 1、0.5、0，缺省为顶部。转换器补偿初始坐标以保持文字对齐位置。自定义轴心、变换或锚点依赖与调整冲突时保留原矩形和轴心。

例如 `LoginRoleList.ini` 的 `Text_GanpeiTitle1` 初始宽高为 300 × 17，锚点 Y 为 1。父级 `Handle_New_0` 宽 299，刷新时按字形占宽排列下一段文字。DX 只有在 `Overflow.NONE` 下才允许 Wrap 拆分文字，此时 Label 的多行开关保留在文件中，实际换行由 Wrap 控制。转换报告在 `wrapInline` 中记录源属性、默认值、声明尺寸是否写入和独立排版对应的 `ResizeHeight`，并以 `hd_wrap_inline_overflow` 提示这一限制。

**适用范围。** `HandleType=1/2` 仅在直属矩形子项高度固定且均符合行高时使用 Wrap。`HandleType=4` 只映射排列，聊天业务逻辑留给脚本。普通 Handle 的 `AutoSize` 可能同时改变宽高，继续按原规则处理。树、Tab 分栏、WndContainer 和显式滚动布局保留专用路径。

**Flex。** 正向横排且允许换行的 FlexHandle 和 WndFlexContainer，在 `JustifyContent=2` 或需要同行、整组垂直对齐时尝试 Wrap。支持 `JustifyContent=0/1/2`、`AlignItems=1/2/3`、`AlignContent=1/2/3`。固定内外边距参与换行。固定宽度且 `AutoLength=1` 时只增长高度，空内容收至上下内边距之和。除[单个子窗口填宽](#wndflexcontainer)外，依赖逐项伸缩、反向排列、自动边距或独立自适应文字的组合不走该路径。原有平均分布仍由 Grid 处理。

**普通 Handle 的排版告警。** [Wrap 映射](../ini_to_prefab/hd_wrap.py)保留子节点的顺序和显隐状态。旧端未开启 `IgnoreInvisibleChild` 时，隐藏项在旧端占位，DX Wrap 会跳过这些子项，报告记录 `hd_layout_hidden_space_partial`。转换器用同一源快照的父子矩形和文字分行预测首次排版，单轴偏差超过 0.5 像素时在 `hd_layout_initial_offset` 中记录最大预测偏差。这两种情况均继续生成并启用 Wrap。预测值不代表引擎实测偏差。

**局部差异。** 固定尺寸 `HandleType=3` 由容器类型直接决定使用 Wrap。独立锚点、变换、动态追加内容、非标准列间距、缺失矩形或特殊文字均记录 `hd_wrap_partial`，保留父级 Wrap。独立处理的文字列在 `independentLabels`，其余文字仍可拆行。无法预测时 `maxInitialOffset` 为 `null`。显式滚动布局仍优先。

**其他容器。** `HandleType=1/2/4` 的行高或子项排版条件无法满足时保留静态结果，原因见 `hd_wrap_static`。Flex 的 Wrap 仍要求首次排版单轴偏差在 0.5 像素以内，超出时记录 `container_mapping_requires_decision`。仅用于预览的 `PreviewCount` 副本不会写入 Prefab。

在 `visualBindings` 查看父级 `layoutArrangement` 和文字 `wrapInline`。预览器尚未支持 Wrap 时，`layoutRefresh.skipped` 标注 `dx_wrap_requires_engine`，无行内文字的布局可在 `dxLayouts` 查看基于预览尺寸的估算，标记为 `wrap_projection_from_preview_sizes`。[回归测试](../tests/test_hd_wrap.py)包含对齐组合、换行、尺寸依赖和 DX 导出往返。字体重测、标点挤压和游戏端刷新仍需在对应客户端确认。

## 4. 多语言扩展与现有映射回归

**富文本与五表限制。** [词条解析](../ini_to_prefab/hd_localization.py)处理公共表、根节点私表以及目标 TXT 优先、KBT 后备的规则。普通文字绑定到实际显示的 Label。启用富文本、词条的 `<text>…</text>` 分段可验证且尺寸模式可映射时，生成 `cc.RichText + cc.Localization`。支持分段文字、换行、引号、`<KEY …>` 和可用同一 TTF 表达的字号与颜色。分段含未知属性、不匹配的字体、描边或阴影时保留静态文字并告警。输入框和占位文字沿用静态文案。见[富文本映射](../ini_to_prefab/hd_rich_text.py)。

在**最终单个预制**上，按 DX `ConvertFireToJson.js` 统计启用的 Label/RichText 词条及 Button/Toggle 提示所引用的不同表，同一张表只计一次。使用五张表可通过校验；第六张会在生成或发布前停止，并列出表名及其引用节点。制作人员可据此合并表或将相应源文案改为字面文本。

| 已有映射 | 保留的规则与新增验收重点 |
|---|---|
| Label 字体与 Button 四态字体 | [hd_fonts.py](../ini_to_prefab/hd_fonts.py) 核对方案与颜色、TTF 资源和样式。普通按钮的 `NormalFont/MouseOverFont/MouseDownFont/DisableFont` 绑定唯一可定位的 TTF Label。源有多个文字目标时沿用回退。用公共颜色覆盖、描边阴影、六档预览及重开后的原字号做回归。 |
| Toggle 八张图、五个字体方案 | [hd_toggle_images.py](../ini_to_prefab/hd_toggle_images.py) 已映射选中/未选中各自的常态、悬停、按下、禁用。五项字体来自 `UncheckFont/MouseOverFont/MouseDownFont/DisableFont/CheckFont`。覆盖缺图、初始勾选、禁用、选中常态单独配字，以及旧 ButtonExt 载体。 |
| Button / Toggle 状态特效 | [hd_state_sfx.py](../ini_to_prefab/hd_state_sfx.py) 已绑定 `cc.SFX` 子节点。Button 可配四态，Toggle 属性面板可配选中/未选中各四态。导出结构为 Toggle 预留十槽。旧 INI 两个独立的禁用悬停特效只在与禁用态等价时合并。覆盖同名、缺资源、不同禁用悬停三个反例，并保留独立的点击音效语义。 |
| 跨节点挂靠与尺寸跟随 | [位置依赖](../ini_to_prefab/hd_widget_graph.py)和[尺寸依赖](../ini_to_prefab/hd_size_widget_graph.py)已处理 `AnchorDst/AnchorArgs`、`StretchAnchorDst/StretchAnchorArgs`。回归兄弟、跨分支、父挂子孙、不同位置/尺寸目标、单轴增量和循环回退。用 `MacroSettingPanel` 的装饰跟随、`CoinShop_FaceSave` 的底板跟随验证调整目标尺寸后的结果。 |
| 交互滚动条 | [hd_scrollbars.py](../ini_to_prefab/hd_scrollbars.py) 和[滚动步长](../ini_to_prefab/hd_scroll_motion.py)已有横/竖轨道、交互滑块、固定滑块、方向按钮和滚轮映射。回归拖滑块、点轨道翻页、点箭头与滚轮步长。覆盖 `AutoResizeSlideButton`、`ScrollButtonUp/Down/Left/Right` 和纵向 `SetpSize`（源键拼写），保留旧步数与像素距离不等价的报告。当前生成显式关闭自动隐藏。ScrollView/PageView 的 `innerContainerWidgetNodeId` 由 DX 导出器根据内容引用分配，验收最终引用与节点。 |
| Sprite 实时背景模糊 | 已在实际绘图 Sprite 的 `cc.SpriteExt.bBackgroundBlur` 上处理 `ImageType=16/17/18/19`，分别为普通、九宫、横三宫、纵三宫。复核切片、缺帧回退、背景随场景变化，以及与 CommonAlpha 同时使用时的结果。[毛玻璃导出回归](../tests/test_hd_sliced_blur_export.py) |

交互滚动条按 KGUI 的 `LinkScroll` 选取最后链接的直属 `WndButton` 滑块。以 `LoginRoleList.ini` 为例，`Scroll_RoleList` 的实际滑块是 `Btn_RoleList`，声明的 `SlideBtn=Btn_MasterSplit` 保留在 `sourceSlideBtn` 中并记录告警。轨道的显隐和透明度与绑定分别处理；缺失方向按钮只影响对应按钮引用。没有初始溢出时，转换器按默认快照识别被隐藏的滚动条控件，由原生 ScrollView 在内容改变时管理显隐。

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
| 图片透明度、模糊与节点级联 | 旧 KGUI `driver/buildagent/decoder.cpp`、`elem/Components/item/itemimage.cpp`。DX `engine/cocos2d/core/components/CCFollowGlobalUIAlpha.js`、`parser/Node.js`、`parser/Sprite.js`、`Lua/Framework/UIMgr.lua` 的 `SetHDUIAlpha` 调用。 |
| 动态预制标注 | DX `engine/cocos2d/core/components/CCNodeLoadPrefabEditorOnly.js`、`project_hd/packages/_common/inspectors/ui/node-load-prefab.js`。游戏导出器 `parser/ConvertFireToJson.js` 清除这个编辑器标注。标注的来源和填写规则见[动态模板检测结果](ui-dependency-tool.md#与-ini-转-prefab-配合)。 |

最终字段名称和类型可在 DX 的 `project_hd/packages/creator-luacpp-support/CreatorReader.fbs` 对照。控件状态数量、是否可编辑和运行行为分别以 Inspector、实际导出器和客户端为依据。
