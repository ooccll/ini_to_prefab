# HD 工程的 INI 属性映射

目标制作工程为 `JX3Client/Tools/CocosCreator/project_hd`。转换器使用目标工程已有的组件。静态的尺寸、颜色、图片或文字仍保存在 Prefab 中，不能复现的动态行为记录在转换报告里。

## 文字的字体方案和颜色

普通 TTF 文字可同时保存静态 Label 和 `cc.LabelExt` 上的字体方案。源 `FontScheme` 对应目标方案编号，显式 `FontColor` 对应目标颜色表中的名称。转换时核对目标表和字体资源。只有源数据明确指定了颜色，才写入命名颜色覆盖。

例如端游 `TeachingTip.ini` 的 `Text_CoverBag` 使用方案 `22` 和颜色 `yellow2`。制作端可在已有 `cc.LabelExt` 上检查这两项。游戏导出文件里的 `fontScheme.schemeId` 是整数编号，`colorOverride` 是目标颜色表解析出的 RGBA。

## 普通按钮

HD 普通按钮在 `cc.Button` 上保存文字目标、四态字体及状态特效。旧 INI 的 `NormalFont`、`MouseOverFont`、`MouseDownFont`、`DisableFont` 分别对应常态、悬停、按下和禁用。旧客户端会修改按钮自身 Handle 里每个直接文字项，而 HD 按钮只有一个文字目标。因此，仅在能确定唯一文字项及其 TTF Label 时绑定。转换后可检查导出数据的 `transObject.labelTarget` 和 `fontSchemes`。

`SfxNormal`、`SfxMouseOver`、`SfxMouseDown`、`SfxDisable` 的值是 Handle 内的特效项名称。特效文件仍由原来生成的 `cc.SFX` 持有。按钮通过节点引用指定每个状态使用的特效。目标不明确或缺少特效资源路径时，该槽留空并记录原因。旧客户端进入未配置状态时可能继续显示上一个特效，游戏端对空槽的播放表现需实机核对。

## 勾选框

`WndCheckBox` 使用 `cc.Toggle` 保存未勾选、已勾选两套常态、悬停、按下和禁用贴图。底图由单独的 Sprite 子节点承载，使导出器能把控件识别为 Toggle，同时保留原点击矩形。只有八个状态均有可解析的 SpriteFrame 时才启用八态切换。INI 中省略的组使用 UITex 的第 0 组。多帧组使用首帧并报告；独立的禁用悬停图与禁用图不同时也会报告。勾选框初始显示帧单独根据勾选及禁用状态选择。

五项字体写入同节点的 `cc.ButtonExt`，其中 `CheckFont` 是已选常态的字体。勾选框的状态特效直接由 `cc.Toggle` 引用；两个额外的禁用悬停特效只有与对应禁用态等价时才能合并。报告的 `visualBindings` 记录各状态来自哪个 INI 字段。

## 字符串表和多语言

查表文字在同一个 Label 节点上生成 `cc.Localization`。交互文字使用其实际显示文字的子节点。公共表来自 `TableType=0`，私表来自 `TableType=1` 和本界面的 `StringTable`。工具同时核对源表词条、目标基准表词条及本次转换显示的文案。导出结果包含基础文案及 `textRef.tablePath`、`textRef.key`，其它语种交给目标工程原有机制处理。

字面文本、空文字保留原样。缺键、目标文案变化、无法等价显示的标记，以及导出时会被合并为静态字符串的 EditBox 输入和占位文字，保留静态结果。可在报告中查找 `hd_localization_static`。目标基准表优先使用 TXT，同名 TXT 缺失时按目标规则读取 KBT；生成计划也记录这项文件优先关系。

## 跨节点挂靠

转换器按旧 INI 的路径查找 `AnchorDst` 和 `StretchAnchorDst`，使用同一个布局快照核对两个节点的位置，再在精简后的 Prefab 中设置 `cc.Widget._target`。支持明确的兄弟节点、跨分支目标和父挂子孙；对单边锚点只设置相应轴。父挂子孙时，Widget 保存源节点自身的局部设计坐标和尺寸作为 `_descendantBaseline`。

`positioning.nodes` 中的 `widget_cross_node` 表示已经写入动态关系。未唯一导出、存在环、由其它布局控制、几何不一致或缺少足够证据的关系，在 `hd_cross_widget_static` 中附有源字段和原因。真实验收可用 `MacroSettingPanel.ini` 的 `Image_Bg_770x510_Ornament`，改变兄弟背景的尺寸后，装饰图应保持右下对齐。

## 交互滚动条

HD 导出器要求轨道是 ScrollView 的直接子节点，滑块及绑定的方向按钮属于这条轨道。源 `AutoResizeSlideButton=0` 可使用固定长度滑块。纵向的上、下按钮和横向的左、右按钮分别绑定为减少、增加滚动偏移。节点名称、按钮状态图和原层级继续沿用源界面。

旧 INI 的步数和目标引擎的滚动距离使用不同单位。目标轨道点击固定翻一屏，滑块拖动会连续移动。旧界面有不同翻页步长、离散拖动或惯性滚轮时，转换报告记录具体差异。源方向按钮在轨道外时保留制作节点，HD 导出器只能引用轨道内的按钮路径。
