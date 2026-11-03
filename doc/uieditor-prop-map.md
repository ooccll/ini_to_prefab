# UIEditor 属性键名中英对照（结构化生成版）

> **不要直接打开本目录的原始生成文件**：`uieditor-prop-map.json` 5.2 MB、`uieditor-prop-index.jsonl` 2.4 MB，远超上下文容量。机器查询一律走 `scripts/query_properties.py --control <控件>`，它只返回指定控件的完整属性目录。本 `.md` 仅供人工查阅，不是查询入口。
> 本表同时显示编辑器属性名和运行时 ini 键；编辑器复合属性不能直接写入 ini。

## 来源与状态

- Wnd 控件: `22`
- Item/Animation 控件: `12`
- 运行时窗口注册: `22`
- 运行时 Item 注册: `11`

## WndButton

继承链：`WndWindow -> WndButton`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndButton.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Trans` | 不规则外形 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Image` | 路径 | `Image` | `scalar` | `` | verified | writable | Image: 路径 |
| `Frame` | 标准帧 | `（未解析）` | `unresolved` | `-1` | unresolved | readonly |  |
| `AnimateType` | 图片类型 | `AnimateType` | `scalar` | `0` | verified | writable | AnimateType: 图片类型 |
| `ImagePos` | 图片位置 | `ImageRelX, ImageRelY` | `multiple_keys` | `` | verified | writable | ImageRelX: X; ImageRelY: Y |
| `ImageSize` | 图片大小 | `ImageWidth, ImageHeight` | `multiple_keys` | `` | verified | writable | ImageWidth: 宽; ImageHeight: 高 |
| `GridLayoutGroup1` | 状态-帧 | `NormalGroup, MouseOverGroup, MouseDownGroup, DisableGroup, NormalFont, MouseOverFont, MouseDownFont, DisableFont` | `multiple_keys` | `` | verified | writable | NormalGroup: 帧 / 常态; MouseOverGroup: 帧 / 移上; MouseDownGroup: 帧 / 按下; DisableGroup: 帧 / 禁用; NormalFont: 字体 / 常态; MouseOverFont: 字体 / 移上; MouseDownFont: 字体 / 按下; DisableFont: 字体 / 禁用 |
| `SfxBind` | 状态-特效 | `SfxNormal, SfxMouseOver, SfxMouseDown, SfxDisable` | `multiple_keys` | `` | verified | writable | SfxNormal: （未知）; SfxMouseOver: （未知）; SfxMouseDown: （未知）; SfxDisable: （未知） |
| `WndButonAlpha` | 透明度 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: 透明度 |
| `ButtonDisable` | 创建时不能按 | `ButtonDisable` | `scalar` | `` | verified | writable | ButtonDisable: 创建时不能按 |
| `$TipDisable` | 禁用态Tip | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |

## WndCheckBox

继承链：`WndWindow -> WndCheckBox`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndCheckBox.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Trans` | 不规则外形 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Image` | 图像所在文件 | `Image` | `scalar` | `` | verified | writable | Image: 图像所在文件 |
| `Frame` | 标准帧 | `（未解析）` | `unresolved` | `-1` | unresolved | readonly |  |
| `AnimateType` | 图片类型 | `AnimateType` | `scalar` | `0` | verified | writable | AnimateType: 图片类型 |
| `ImagePos` | 图片位置 | `ImageRelX, ImageRelY` | `multiple_keys` | `` | verified | writable | ImageRelX: X; ImageRelY: Y |
| `ImageSize` | 图片大小 | `ImageWidth, ImageHeight` | `multiple_keys` | `` | verified | writable | ImageWidth: 宽; ImageHeight: 高 |
| `RadioButton` | 多选一 | `RadioButton` | `scalar` | `` | verified | writable | RadioButton: 多选一 |
| `CheckedWhenCreate` | 默认选中 | `CheckedWhenCreate` | `scalar` | `` | verified | writable | CheckedWhenCreate: 默认选中 |
| `DisableCheck` | 默认不更改状态 | `DisableCheck` | `scalar` | `` | verified | writable | DisableCheck: 默认不更改状态 |
| `AnimGridGroup` | 状态-帧 | `UnCheckAndEnable, UnCheckedAndEnableWhenMouseOver, Checking, CheckAndEnable, CheckedAndEnableWhenMouseOver, UnChecking, UnCheckAndDisable, UnCheckedAndDisableWhenMouseOver, CheckAndDisable, CheckedAndDisableWhenMouseOver` | `multiple_keys` | `` | verified | writable | UnCheckAndEnable: 未选中 / 常态; UnCheckedAndEnableWhenMouseOver: 未选中 / 移上; Checking: 未选中 / 按下; CheckAndEnable: 选中 / 常态; CheckedAndEnableWhenMouseOver: 选中 / 移上; UnChecking: 选中 / 按下; UnCheckAndDisable: （未知）; UnCheckedAndDisableWhenMouseOver: （未知）; CheckAndDisable: （未知）; CheckedAndDisableWhenMouseOver: （未知） |
| `FontGridGroup` | 状态-字体 | `UncheckFont, MouseOverFont, MouseDownFont, CheckFont, DisableFont` | `multiple_keys` | `` | verified | writable | UncheckFont: 未选中 / 常态; MouseOverFont: 未选中 / 移上; MouseDownFont: 未选中 / 按下; CheckFont: （未知）; DisableFont: （未知） |
| `SfxBind2` | 状态-特效 | `SfxUnCheckAndEnable, SfxCheckAndEnable, SfxUnCheckAndEnableOver, SfxCheckAndEnableOver, SfxChecking, SfxUnChecking, SfxUnCheckAndDisable, SfxCheckAndDisable, SfxUnCheckAndDisableOver, SfxCheckAndDisableOver` | `multiple_keys` | `` | verified | writable | SfxUnCheckAndEnable: 常态 / 未选中; SfxCheckAndEnable: 常态 / 选中; SfxUnCheckAndEnableOver: 移入 / 未选中; SfxCheckAndEnableOver: 移入 / 选中; SfxChecking: 按下 / 未选中; SfxUnChecking: 按下 / 选中; SfxUnCheckAndDisable: 禁用 / 未选中; SfxCheckAndDisable: 禁用 / 选中; SfxUnCheckAndDisableOver: 禁用移入 / 未选中; SfxCheckAndDisableOver: 禁用移入 / 选中 |
| `$TipChecked` | 选中态Tip | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `$TipDisable` | 禁用态Tip | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |

## WndContainer

继承链：`WndWindow -> WndContainer`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndContainer.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ContainerType` | Wnd容器类型 | `ContainerType` | `scalar` | `0` | verified | writable | ContainerType: Wnd容器类型 |
| `Column` | 列模式 | `Column` | `scalar` | `` | verified | writable | Column: 列模式 |
| `Align` | 对齐 | `HAlign, VAlign` | `multiple_keys` | `` | verified | writable | HAlign: 水平; VAlign: 垂直 |
| `PreviewCount` | 子项预览数量 | `PreviewCount` | `scalar` | `0` | verified | writable | PreviewCount: 子项预览数量 |
| `ShapTexture` | 主体遮罩路径 | `ShapTexture` | `scalar` | `` | verified | writable | ShapTexture: 主体遮罩路径 |
| `ShapTextureTop` | 滚动顶部遮罩 | `ShapTextureTop` | `scalar` | `` | verified | writable | ShapTextureTop: 滚动顶部遮罩 |
| `ShapTextureBottom` | 滚动底部遮罩 | `ShapTextureBottom` | `scalar` | `` | verified | writable | ShapTextureBottom: 滚动底部遮罩 |
| `DrawStyle` | 遮罩 | `DrawStyle` | `scalar` | `` | verified | writable | DrawStyle: 遮罩 |
| `AlphaShap` | 开启遮罩半透 | `AlphaShap` | `scalar` | `` | verified | writable | AlphaShap: 开启遮罩半透 |

## WndEdit

继承链：`WndWindow -> WndEdit`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndEdit.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Type` | 类型 | `Type` | `scalar` | `0` | verified | writable | Type: 类型 |
| `Align` | 行内对齐 | `HAlign, VAlign` | `multiple_keys` | `` | verified | writable | HAlign: 水平; VAlign: 垂直 |
| `ContentAlign` | 整体对齐 | `ContentVAlign` | `scalar` | `` | verified | writable | ContentVAlign: 垂直 |
| `MultiLine` | 多行显示 | `MultiLine` | `scalar` | `False` | verified | writable | MultiLine: 多行显示 |
| `PasteInfo` | 黏贴带信息 | `PasteInfo` | `scalar` | `False` | verified | writable | PasteInfo: 黏贴带信息 |
| `Password` | 密码 | `Password` | `scalar` | `False` | verified | writable | Password: 密码 |
| `GetTrueContent` | 显示密码内容 | `GetTrueContent` | `scalar` | `False` | verified | writable | GetTrueContent: 显示密码内容 |
| `MaxLen` | 允许输入文字长度 | `MaxLen` | `scalar` | `32` | verified | writable | MaxLen: 允许输入文字长度 |
| `FontSpacing` | 字间距 | `FontSpacing` | `scalar` | `0` | verified | writable | FontSpacing: 字间距 |
| `RowSpacing` | 行间距 | `RowSpacing` | `scalar` | `0` | verified | writable | RowSpacing: 行间距 |
| `FocusBgColorAlpha` | 焦点背景alpha | `FocusBgColorAlpha` | `scalar` | `255` | verified | writable | FocusBgColorAlpha: 焦点背景alpha |
| `FocusBgColor` | 焦点背景颜色 | `FocusBgColor` | `scalar` | `` | verified | writable | FocusBgColor: 焦点背景颜色 |
| `SelectBgColorAlpha` | 选择部分背景alpha | `SelectBgColorAlpha` | `scalar` | `255` | verified | writable | SelectBgColorAlpha: 选择部分背景alpha |
| `SelectBgColor` | 选择部分背景颜色 | `SelectBgColor` | `scalar` | `` | verified | writable | SelectBgColor: 选择部分背景颜色 |
| `CaretFontScheme` | 光标字体方案 | `CaretFontScheme` | `scalar` | `0` | verified | writable | CaretFontScheme: 光标字体方案 |
| `SelFontScheme` | 选中部分字体方案 | `SelFontScheme` | `scalar` | `0` | verified | writable | SelFontScheme: 选中部分字体方案 |
| `FontScheme` | 字体方案 | `FontScheme` | `scalar` | `0` | verified | writable | FontScheme: 字体方案 |
| `OpenResetNum` | 数字类型开启限制 | `OpenResetNum` | `scalar` | `False` | verified | writable | OpenResetNum: 数字类型开启限制 |
| `TextMaxNum` | 最大值 | `TextMaxNum` | `scalar` | `32` | verified | writable | TextMaxNum: 最大值 |
| `TextMinNum` | 最小值 | `TextMinNum` | `scalar` | `-1` | verified | writable | TextMinNum: 最小值 |
| `OrgPlaceholder` | 直接显示 | `OrgPlaceholder` | `scalar` | `False` | verified | writable | OrgPlaceholder: 直接显示 |
| `$Placeholder` | 文字内容 | `$Placeholder` | `scalar` | `` | verified | writable | $Placeholder: 文字内容 |
| `PlaceholderTableType` | 文字字符串表 | `PlaceholderTableType` | `scalar` | `0` | verified | writable | PlaceholderTableType: 文字字符串表 |
| `PlaceholderFontScheme` | 字体 | `PlaceholderFontScheme` | `scalar` | `0` | verified | writable | PlaceholderFontScheme: 字体 |
| `PlaceholderTextHAlign` | 行内对齐 | `PlaceholderHAlign` | `scalar` | `` | verified | writable | PlaceholderHAlign: 水平 |
| `PlaceholderTextVAlign` | 垂直对齐 | `PlaceholderVAlign` | `scalar` | `` | verified | writable | PlaceholderVAlign: 整体垂直 |

## WndFlexContainer

继承链：`WndWindow -> WndContainer -> WndFlexContainer`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndFlexContainer.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ContainerType` | Wnd容器类型 | `ContainerType` | `scalar` | `0` | verified | writable | ContainerType: Wnd容器类型 |
| `Column` | 列模式 | `Column` | `scalar` | `` | verified | writable | Column: 列模式 |
| `Align` | 对齐 | `HAlign, VAlign` | `multiple_keys` | `` | verified | writable | HAlign: 水平; VAlign: 垂直 |
| `PreviewCount` | 子项预览数量 | `PreviewCount` | `scalar` | `0` | verified | writable | PreviewCount: 子项预览数量 |
| `ShapTexture` | 主体遮罩路径 | `ShapTexture` | `scalar` | `` | verified | writable | ShapTexture: 主体遮罩路径 |
| `ShapTextureTop` | 滚动顶部遮罩 | `ShapTextureTop` | `scalar` | `` | verified | writable | ShapTextureTop: 滚动顶部遮罩 |
| `ShapTextureBottom` | 滚动底部遮罩 | `ShapTextureBottom` | `scalar` | `` | verified | writable | ShapTextureBottom: 滚动底部遮罩 |
| `DrawStyle` | 遮罩 | `DrawStyle` | `scalar` | `` | verified | writable | DrawStyle: 遮罩 |
| `AlphaShap` | 开启遮罩半透 | `AlphaShap` | `scalar` | `` | verified | writable | AlphaShap: 开启遮罩半透 |
| `Direction` | 布局方向 | `Direction` | `scalar` | `1` | verified | writable | Direction: 布局方向 |
| `FlexDirection` | 行列模式 | `FlexDirection` | `scalar` | `2` | verified | writable | FlexDirection: 行列模式 |
| `Wrap` | 换行 | `Wrap` | `scalar` | `0` | verified | writable | Wrap: 换行 |
| `JustifyContent` | 整体对齐(X轴) | `JustifyContent` | `scalar` | `0` | verified | writable | JustifyContent: 整体对齐(X轴) |
| `AlignContent` | 整体对齐(Y轴) | `AlignContent` | `scalar` | `1` | verified | writable | AlignContent: 整体对齐(Y轴) |
| `AlignItems` | 单行\|单列对齐 | `AlignItems` | `scalar` | `1` | verified | writable | AlignItems: 单行\|单列对齐 |
| `AutoLength` | 自动变长 | `AutoLength` | `scalar` | `` | verified | writable | AutoLength: 自动变长 |
| `FlexPadding` | 边距设置 | `FlexPaddingLeft, FlexPaddingRight, FlexPaddingTop, FlexPaddingBottom` | `multiple_keys` | `` | verified | writable | FlexPaddingLeft: （未知）; FlexPaddingRight: （未知）; FlexPaddingTop: （未知）; FlexPaddingBottom: （未知） |

## WndFrame

继承链：`WndWindow -> WndFrame`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndFrame.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ShowModeID` | 显示模式 | `ShowModeID` | `scalar` | `` | verified | writable | ShowModeID: 显示模式 |
| `._Parent` | 窗口层级 | `._Parent` | `scalar` | `Normal` | verified | writable | ._Parent: 窗口层级 |
| `ShowWhenHideUI` | UI隐藏时仍显示 | `ShowWhenHideUI` | `scalar` | `` | verified | writable | ShowWhenHideUI: UI隐藏时仍显示 |
| `IsShowCloseAnimate` | 显示关闭动画 | `IsShowCloseAnimate` | `scalar` | `` | verified | writable | IsShowCloseAnimate: 显示关闭动画 |
| `MultiFrame` | 多个实例 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `IsCorrectPosAfterDrag` | 拖动后自动修正位置 | `IsCorrectPosAfterDrag` | `scalar` | `` | verified | writable | IsCorrectPosAfterDrag: 拖动后自动修正位置 |
| `ClassName` | 构造类名 | `ClassName` | `scalar` | `` | verified | writable | ClassName: 构造类名 |
| `DisableBreath` | 禁用OnFrameBreathe | `DisableBreath` | `scalar` | `` | verified | writable | DisableBreath: 禁用OnFrameBreathe |
| `RenderEvent` | 调用OnFrameRender | `RenderEvent` | `scalar` | `` | verified | writable | RenderEvent: 调用OnFrameRender |
| `StringTable` | 字符串组件 | `StringTable` | `scalar` | `` | verified | writable | StringTable: 字符串组件 |
| `IsCustomDragable` | 允许用户拖动 | `IsCustomDragable` | `scalar` | `` | verified | writable | IsCustomDragable: 允许用户拖动 |
| `DragAreaStart` | 拖动坐标 | `DragAreaLeft, DragAreaTop` | `multiple_keys` | `` | verified | writable | DragAreaLeft: X; DragAreaTop: Y |
| `DragArea` | 拖动区域 | `DragAreaWidth, DragAreaHeight` | `multiple_keys` | `` | verified | writable | DragAreaWidth: 宽; DragAreaHeight: 高 |
| `FollowMouse` | 跟随鼠标移动 | `FollowMouse` | `scalar` | `` | verified | writable | FollowMouse: 跟随鼠标移动 |
| `FollowMouseOffset` | 相对鼠标偏移量 | `FollowMouseOffsetX, FollowMouseOffsetY` | `multiple_keys` | `` | verified | writable | FollowMouseOffsetX: X; FollowMouseOffsetY: Y |
| `EnableTabChangeFocus` | tab切换窗口内焦点 | `EnableTabChangeFocus` | `scalar` | `` | verified | writable | EnableTabChangeFocus: tab切换窗口内焦点 |
| `MouseFollowFocus` | 鼠标自动移动到焦点 | `MouseFollowFocus` | `scalar` | `` | verified | writable | MouseFollowFocus: 鼠标自动移动到焦点 |
| `CustomWndFrameFouces` | 焦点设置组件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `SyncExportToLua` | 控件导出到脚本 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |

## WndList

继承链：`WndWindow -> WndContainer -> WndFlexContainer -> WndList`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndList.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ContainerType` | Wnd容器类型 | `ContainerType` | `scalar` | `0` | verified | writable | ContainerType: Wnd容器类型 |
| `Column` | 列模式 | `Column` | `scalar` | `` | verified | writable | Column: 列模式 |
| `Align` | 对齐 | `HAlign, VAlign` | `multiple_keys` | `` | verified | writable | HAlign: 水平; VAlign: 垂直 |
| `PreviewCount` | 子项预览数量 | `PreviewCount` | `scalar` | `0` | verified | writable | PreviewCount: 子项预览数量 |
| `ShapTexture` | 主体遮罩路径 | `ShapTexture` | `scalar` | `` | verified | writable | ShapTexture: 主体遮罩路径 |
| `ShapTextureTop` | 滚动顶部遮罩 | `ShapTextureTop` | `scalar` | `` | verified | writable | ShapTextureTop: 滚动顶部遮罩 |
| `ShapTextureBottom` | 滚动底部遮罩 | `ShapTextureBottom` | `scalar` | `` | verified | writable | ShapTextureBottom: 滚动底部遮罩 |
| `DrawStyle` | 遮罩 | `DrawStyle` | `scalar` | `` | verified | writable | DrawStyle: 遮罩 |
| `AlphaShap` | 开启遮罩半透 | `AlphaShap` | `scalar` | `` | verified | writable | AlphaShap: 开启遮罩半透 |
| `Direction` | 布局方向 | `Direction` | `scalar` | `1` | verified | writable | Direction: 布局方向 |
| `FlexDirection` | 行列模式 | `FlexDirection` | `scalar` | `2` | verified | writable | FlexDirection: 行列模式 |
| `Wrap` | 换行 | `Wrap` | `scalar` | `0` | verified | writable | Wrap: 换行 |
| `JustifyContent` | 整体对齐(X轴) | `JustifyContent` | `scalar` | `0` | verified | writable | JustifyContent: 整体对齐(X轴) |
| `AlignContent` | 整体对齐(Y轴) | `AlignContent` | `scalar` | `1` | verified | writable | AlignContent: 整体对齐(Y轴) |
| `AlignItems` | 单行\|单列对齐 | `AlignItems` | `scalar` | `1` | verified | writable | AlignItems: 单行\|单列对齐 |
| `AutoLength` | 自动变长 | `AutoLength` | `scalar` | `` | verified | writable | AutoLength: 自动变长 |
| `FlexPadding` | 边距设置 | `FlexPaddingLeft, FlexPaddingRight, FlexPaddingTop, FlexPaddingBottom` | `multiple_keys` | `` | verified | writable | FlexPaddingLeft: （未知）; FlexPaddingRight: （未知）; FlexPaddingTop: （未知）; FlexPaddingBottom: （未知） |

## WndListNode

继承链：`WndWindow -> WndListNode`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndListNode.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Image` | 路径 | `Image` | `scalar` | `` | verified | writable | Image: 路径 |
| `ImageType` | 图像类型 | `ImageType` | `scalar` | `0` | verified | writable | ImageType: 图像类型 |
| `GridLayoutGroup1` | 状态-帧 | `NormalFrame, MouseOverFrame, MouseDownFrame, SelectedFrame` | `multiple_keys` | `` | verified | writable | NormalFrame: 帧 / 常态; MouseOverFrame: 帧 / 移上; MouseDownFrame: 帧 / 按下; SelectedFrame: 帧 / 选中 |

## WndMinimap

继承链：`WndWindow -> WndMinimap`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndMinimap.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `sharptexture` | 遮罩路径 | `sharptexture` | `scalar` | `` | verified | writable | sharptexture: 遮罩路径 |
| `AlphaShap` | 开启遮罩半透 | `AlphaShap` | `scalar` | `` | verified | writable | AlphaShap: 开启遮罩半透 |

## WndMovie

继承链：`WndWindow -> WndMovie`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndMovie.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `IsLoop` | 循环播放 | `IsLoop` | `scalar` | `False` | verified | writable | IsLoop: 循环播放 |

## WndNewScrollBar

继承链：`WndWindow -> WndNewScrollBar`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndNewScrollBar.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Type` | 滚动条类型 | `Type` | `scalar` | `0` | verified | writable | Type: 滚动条类型 |
| `AutoHideSlideButton` | 自动隐藏滑块 | `AutoHideSlideButton` | `scalar` | `False` | verified | writable | AutoHideSlideButton: 自动隐藏滑块 |
| `AutoResizeSlideButton` | 自动改变滑块大小 | `AutoResizeSlideButton` | `scalar` | `False` | verified | writable | AutoResizeSlideButton: 自动改变滑块大小 |
| `StepCount` | 待滚动的项数 | `StepCount` | `scalar` | `0` | verified | writable | StepCount: 待滚动的项数 |
| `PageStepCount` | 每页的项数 | `PageStepCount` | `scalar` | `0` | verified | writable | PageStepCount: 每页的项数 |
| `SlideBtn` | 滑动按钮 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |

## WndPage

继承链：`WndWindow -> WndPage`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndPage.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Trans` | 不规则外形 | `（未解析）` | `unresolved` | `False` | unresolved | readonly |  |
| `Frame` | 帧数 | `（未解析）` | `unresolved` | `-1` | unresolved | readonly |  |
| `Image` | 背景图 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |

## WndPageSet

继承链：`WndWindow -> WndPageSet`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndPageSet.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Trans` | 不规则外形 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `Frame` | 帧数 | `（未解析）` | `unresolved` | `-1` | unresolved | readonly |  |
| `Image` | 背景图 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PageCount` | 页数 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `CustomWndPagSet` | 页面设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |

## WndScene

继承链：`WndWindow -> WndScene`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndScene.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `EnableFrameMove` | 每帧绘制 | `EnableFrameMove` | `scalar` | `False` | verified | writable | EnableFrameMove: 每帧绘制 |
| `EnableAlpha` | 透明背景 | `EnableAlpha` | `scalar` | `False` | verified | writable | EnableAlpha: 透明背景 |
| `DisableRenderSkyBox` | 不绘制天空盒 | `DisableRenderSkyBox` | `scalar` | `False` | verified | writable | DisableRenderSkyBox: 不绘制天空盒 |
| `DisableRenderTerrain` | 不绘制地形 | `DisableRenderTerrain` | `scalar` | `False` | verified | writable | DisableRenderTerrain: 不绘制地形 |

## WndScroll

继承链：`WndWindow -> WndScroll`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndScroll.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `SetpSize` | 滚动步长 | `SetpSize` | `scalar` | `0` | verified | writable | SetpSize: 滚动步长 |
| `EnableDragScrolling` | 支持鼠标拖动滚动 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `AnimateWheelScrolling` | 滚轮动画滚动 | `AnimateWheelScrolling` | `scalar` | `False` | verified | writable | AnimateWheelScrolling: 滚轮动画滚动 |
| `WheelScrollSpeed` | 滚轮滚动速度 | `WheelScrollSpeed` | `scalar` | `0` | verified | writable | WheelScrollSpeed: 滚轮滚动速度 |
| `ScrollContainer` | 滚动容器 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ScrollButtonDown` | 按钮下 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ScrollButtonUp` | 按钮上 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `VerScrollBar` | 滚动 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ScrollButtonRight` | 右 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ScrollButtonLeft` | 左 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `HorScrollBar` | 滚动 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |

## WndScrollBar

继承链：`WndWindow -> WndScrollBar`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndScrollBar.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Size` | 大小 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Alpha` | Alpha值 | `（未解析）` | `unresolved` | `255` | unresolved | readonly |  |
| `LockShowAndHide` | 节点显示隐藏 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `PivotScale` | 锚点缩放 | `（未解析）` | `unresolved` | `1` | unresolved | readonly |  |
| `Pivot` | 锚点Pivot | `（未解析）` | `unresolved` | `0.5` | unresolved | readonly |  |
| `WndClassName` | 通用构造类名 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefPath` | 引用ini文件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefNode` | 引用控件名 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefSize` | 大小 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `AreaFile` | 区域文件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `BreatheWhenHide` | 不可见时调用breathe | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `WndMoveable` | 可内部拖动 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DummyWnd` | 哑窗口 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `MousePenetrable` | 鼠标穿透 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `TipRichText` | 是否富文本 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ShowTipType` | Tip显示位置 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipBgPath` | Tip背景 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `TipBgFrame` | Tip帧数 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipBgAlpha` | Tip背景透明度 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AnchorDst` | 目标控件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `AnchorArgs` | 锚点偏移设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `AnchorDefault` | 默认 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `StretchAnchorDst` | 目标控件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StretchAnchorArgs` | 关联边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Type` | 滚动条类型 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AutoHideSlideButton` | 自动隐藏滑块 | `（未解析）` | `unresolved` | `False` | unresolved | readonly |  |
| `AutoResizeSlideButton` | 自动改变滑块大小 | `（未解析）` | `unresolved` | `False` | unresolved | readonly |  |
| `StepCount` | 待滚动的项数 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `PageStepCount` | 每页的项数 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `SlideBtn` | 滑动按钮 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |

## WndSFX

继承链：`WndWindow -> WndSFX`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndSFX.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `SFXFile` | SFX路径 | `SFXFile` | `scalar` | `` | verified | writable | SFXFile: SFX路径 |
| `Loop` | 循环播放 | `Loop` | `scalar` | `False` | verified | writable | Loop: 循环播放 |
| `EnableClearZ` | EnableClearZ | `EnableClearZ` | `scalar` | `False` | verified | writable | EnableClearZ: （未知） |
| `WndButonAlpha` | Alpha | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha |
| `Scale` | Scale | `Scale` | `scalar` | `1` | verified | writable | Scale: （未知） |
| `Angle` | Angle | `Angle` | `scalar` | `0` | verified | writable | Angle: （未知） |

## WndTreeList

继承链：`WndWindow -> WndContainer -> WndFlexContainer -> WndList -> WndTreeList`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndTreeList.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ContainerType` | Wnd容器类型 | `ContainerType` | `scalar` | `0` | verified | writable | ContainerType: Wnd容器类型 |
| `Column` | 列模式 | `Column` | `scalar` | `` | verified | writable | Column: 列模式 |
| `Align` | 对齐 | `HAlign, VAlign` | `multiple_keys` | `` | verified | writable | HAlign: 水平; VAlign: 垂直 |
| `PreviewCount` | 子项预览数量 | `PreviewCount` | `scalar` | `0` | verified | writable | PreviewCount: 子项预览数量 |
| `ShapTexture` | 主体遮罩路径 | `ShapTexture` | `scalar` | `` | verified | writable | ShapTexture: 主体遮罩路径 |
| `ShapTextureTop` | 滚动顶部遮罩 | `ShapTextureTop` | `scalar` | `` | verified | writable | ShapTextureTop: 滚动顶部遮罩 |
| `ShapTextureBottom` | 滚动底部遮罩 | `ShapTextureBottom` | `scalar` | `` | verified | writable | ShapTextureBottom: 滚动底部遮罩 |
| `DrawStyle` | 遮罩 | `DrawStyle` | `scalar` | `` | verified | writable | DrawStyle: 遮罩 |
| `AlphaShap` | 开启遮罩半透 | `AlphaShap` | `scalar` | `` | verified | writable | AlphaShap: 开启遮罩半透 |
| `Direction` | 布局方向 | `Direction` | `scalar` | `1` | verified | writable | Direction: 布局方向 |
| `FlexDirection` | 行列模式 | `FlexDirection` | `scalar` | `2` | verified | writable | FlexDirection: 行列模式 |
| `Wrap` | 换行 | `Wrap` | `scalar` | `0` | verified | writable | Wrap: 换行 |
| `JustifyContent` | 整体对齐(X轴) | `JustifyContent` | `scalar` | `0` | verified | writable | JustifyContent: 整体对齐(X轴) |
| `AlignContent` | 整体对齐(Y轴) | `AlignContent` | `scalar` | `1` | verified | writable | AlignContent: 整体对齐(Y轴) |
| `AlignItems` | 单行\|单列对齐 | `AlignItems` | `scalar` | `1` | verified | writable | AlignItems: 单行\|单列对齐 |
| `AutoLength` | 自动变长 | `AutoLength` | `scalar` | `` | verified | writable | AutoLength: 自动变长 |
| `FlexPadding` | 边距设置 | `FlexPaddingLeft, FlexPaddingRight, FlexPaddingTop, FlexPaddingBottom` | `multiple_keys` | `` | verified | writable | FlexPaddingLeft: （未知）; FlexPaddingRight: （未知）; FlexPaddingTop: （未知）; FlexPaddingBottom: （未知） |
| `SingleExpand` | 单项展开 | `SingleExpand` | `scalar` | `False` | verified | writable | SingleExpand: 单项展开 |

## WndTreeNode

继承链：`WndWindow -> WndTreeNode`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndTreeNode.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Level` | 树叶层级 | `Level` | `scalar` | `0` | verified | writable | Level: 树叶层级 |
| `IndentWidth` | 缩进宽度 | `IndentWidth` | `scalar` | `0` | verified | writable | IndentWidth: 缩进宽度 |
| `IconImage` | 树叶图像 | `IconImage` | `scalar` | `` | verified | writable | IconImage: 树叶图像 |
| `IconGroup` | 树叶-帧 | `CollapseIconFrame, ExpandIconFrame` | `multiple_keys` | `` | verified | writable | CollapseIconFrame: （未知）; ExpandIconFrame: （未知） |
| `IconStart` | 树叶坐标 | `IconLeft, IconTop` | `multiple_keys` | `` | verified | writable | IconLeft: X; IconTop: Y |
| `IconSize` | 树叶大小 | `IconWidth, IconHeight` | `multiple_keys` | `` | verified | writable | IconWidth: 宽; IconHeight: 高 |
| `TitleImage` | 标题背景图像 | `TitleImage` | `scalar` | `` | verified | writable | TitleImage: 标题背景图像 |
| `TitleGroup` | 标题背景-帧 | `CollapseFrame, ExpandFrame, MouseOverFrame, MouseDownFrame, SelectedFrame, DisableFrame` | `multiple_keys` | `` | verified | writable | CollapseFrame: （未知）; ExpandFrame: （未知）; MouseOverFrame: （未知）; MouseDownFrame: （未知）; SelectedFrame: （未知）; DisableFrame: （未知） |

## WndWebCef

继承链：`WndWindow -> WndWebCef`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndWebCef.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `$URL` | 网址 | `$URL` | `scalar` | `` | verified | writable | $URL: 网址 |

## WndWebView2

继承链：`WndWindow -> WndWebView2`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndWebView2.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Size` | 大小 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Alpha` | Alpha值 | `（未解析）` | `unresolved` | `255` | unresolved | readonly |  |
| `LockShowAndHide` | 节点显示隐藏 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `PivotScale` | 锚点缩放 | `（未解析）` | `unresolved` | `1` | unresolved | readonly |  |
| `Pivot` | 锚点Pivot | `（未解析）` | `unresolved` | `0.5` | unresolved | readonly |  |
| `WndClassName` | 通用构造类名 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefPath` | 引用ini文件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefNode` | 引用控件名 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefSize` | 大小 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `AreaFile` | 区域文件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `BreatheWhenHide` | 不可见时调用breathe | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `WndMoveable` | 可内部拖动 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DummyWnd` | 哑窗口 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `MousePenetrable` | 鼠标穿透 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `TipRichText` | 是否富文本 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ShowTipType` | Tip显示位置 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipBgPath` | Tip背景 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `TipBgFrame` | Tip帧数 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipBgAlpha` | Tip背景透明度 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AnchorDst` | 目标控件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `AnchorArgs` | 锚点偏移设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `AnchorDefault` | 默认 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `StretchAnchorDst` | 目标控件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StretchAnchorArgs` | 关联边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `$URL` | 网址 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |

## WndWindow

继承链：`WndWindow`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniWnd/WndWindow.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `Size` | 大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `Alpha` | Alpha值 | `Alpha` | `scalar` | `255` | verified | writable | Alpha: Alpha值 |
| `LockShowAndHide` | 节点显示隐藏 | `LockShowAndHide` | `scalar` | `` | verified | writable | LockShowAndHide: 节点显示隐藏 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `WndClassName` | `scalar` | `` | verified | writable | WndClassName: 通用构造类名 |
| `RefPath` | 引用ini文件 | `RefPath` | `scalar` | `` | verified | writable | RefPath: 引用ini文件 |
| `RefNode` | 引用控件名 | `RefNode` | `scalar` | `` | verified | writable | RefNode: 引用控件名 |
| `RefSize` | 大小 | `RefWidth, RefHeight` | `multiple_keys` | `` | verified | writable | RefWidth: 宽; RefHeight: 高 |
| `AreaFile` | 区域文件 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域文件 |
| `AreaShow` | 显示区域 | `AreaShow` | `scalar` | `` | verified | writable | AreaShow: 显示区域 |
| `BreatheWhenHide` | 不可见时调用breathe | `BreatheWhenHide` | `scalar` | `` | verified | writable | BreatheWhenHide: 不可见时调用breathe |
| `WndMoveable` | 可内部拖动 | `WndMoveable` | `scalar` | `` | verified | writable | WndMoveable: 可内部拖动 |
| `DummyWnd` | 哑窗口 | `DummyWnd` | `scalar` | `` | verified | writable | DummyWnd: 哑窗口 |
| `UnLoad` | 模板 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DisableBringToTop` | 禁止自动移动到上层 | `DisableBringToTop` | `scalar` | `` | verified | writable | DisableBringToTop: 禁止自动移动到上层 |
| `MousePenetrable` | 鼠标穿透 | `MousePenetrable` | `scalar` | `` | verified | writable | MousePenetrable: 鼠标穿透 |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `$Tip` | Tip文字显示内容 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点偏移设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点偏移设置 |
| `AnchorDefault` | 默认 | `AnchorDefault` | `scalar` | `0` | verified | writable | AnchorDefault: 默认 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 关联边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 关联边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `DefaultState` | `scalar` | `0` | verified | writable | DefaultState: 默认状态 |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |

## Animate

继承链：`Item -> Animate`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/Animate.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | writable | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | writable | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | writable | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | writable | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | writable | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `LoopCount` | 播放次数 | `LoopCount` | `scalar` | `-1` | verified | writable | LoopCount: 播放次数 |
| `Alpha` | Alpha | `Alpha` | `scalar` | `255` | verified | writable | Alpha: （未知） |
| `AnimatePercent` | 动画百分比 | `AnimatePercent` | `scalar` | `1` | verified | writable | AnimatePercent: 动画百分比 |
| `Image` | 路径 | `Image` | `scalar` | `` | verified | writable | Image: 路径 |
| `Group` | 动画组 | `Group` | `scalar` | `-1` | verified | writable | Group: 动画组 |

## Box

继承链：`Item -> Box`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/Box.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | writable | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | writable | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | writable | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | writable | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | writable | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `IconID` | 序列号 | `IconID` | `scalar` | `0` | verified | writable | IconID: 序列号 |

## FlexHandle

继承链：`Item -> Handle -> FlexHandle`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/FlexHandle.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | writable | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | writable | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | writable | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | writable | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | writable | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefPath` | 引用ini文件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefNode` | 引用控件名 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefSize` | 大小 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `HandleType` | 容器类型 | `HandleType` | `scalar` | `0` | verified | writable | HandleType: 容器类型 |
| `RowReverse` | 子项由下至上排列 | `RowReverse` | `scalar` | `` | verified | writable | RowReverse: 子项由下至上排列 |
| `Align` | 行内对齐 | `HAlign, VAlign` | `multiple_keys` | `` | verified | writable | HAlign: 水平; VAlign: 垂直 |
| `ContentAlign` | 整体对齐 | `ContentVAlign` | `scalar` | `` | verified | writable | ContentVAlign: 垂直 |
| `PreviewCount` | 子项预览数量 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `RowInfo` | 行高 | `MinRowHeight, MaxRowHeight` | `multiple_keys` | `` | verified | writable | MinRowHeight: 最小; MaxRowHeight: 最大 |
| `RowSpacing` | 行间距 | `RowSpacing` | `scalar` | `0` | verified | writable | RowSpacing: 行间距 |
| `FirstItemPosType` | 首元素坐标方式 | `FirstItemPosType` | `scalar` | `0` | verified | writable | FirstItemPosType: 首元素坐标方式 |
| `ControlShow` | 控制子控件显隐 | `ControlShow` | `scalar` | `` | verified | writable | ControlShow: 控制子控件显隐 |
| `IgnoreInvisibleChild` | 忽略隐藏元素 | `IgnoreInvisibleChild` | `scalar` | `` | verified | writable | IgnoreInvisibleChild: 忽略隐藏元素 |
| `PixelScroll` | 遮罩 | `PixelScroll` | `scalar` | `` | verified | writable | PixelScroll: 遮罩 |
| `AlphaShap` | 开启遮罩半透 | `AlphaShap` | `scalar` | `` | verified | writable | AlphaShap: 开启遮罩半透 |
| `ShapTexture` | 主体遮罩路径 | `ShapTexture` | `scalar` | `` | verified | writable | ShapTexture: 主体遮罩路径 |
| `ShapTextureTop` | 滚动顶部遮罩 | `ShapTextureTop` | `scalar` | `` | verified | writable | ShapTextureTop: 滚动顶部遮罩 |
| `ShapTextureBottom` | 滚动底部遮罩 | `ShapTextureBottom` | `scalar` | `` | verified | writable | ShapTextureBottom: 滚动底部遮罩 |
| `ReverseMask` | 反向效果 | `ReverseMask` | `scalar` | `` | verified | writable | ReverseMask: 反向效果 |
| `$AppendString` | 富文本生成 | `$AppendString` | `scalar` | `` | verified | writable | $AppendString: 富文本生成 |
| `AppendStringType` | 富文本字符串表 | `AppendStringType` | `scalar` | `0` | verified | writable | AppendStringType: 富文本字符串表 |
| `Direction` | 布局方向 | `Direction` | `scalar` | `1` | verified | writable | Direction: 布局方向 |
| `FlexDirection` | 行列模式 | `FlexDirection` | `scalar` | `2` | verified | writable | FlexDirection: 行列模式 |
| `Wrap` | 换行 | `Wrap` | `scalar` | `0` | verified | writable | Wrap: 换行 |
| `JustifyContent` | 整体对齐(X轴) | `JustifyContent` | `scalar` | `0` | verified | writable | JustifyContent: 整体对齐(X轴) |
| `AlignContent` | 整体对齐(Y轴) | `AlignContent` | `scalar` | `1` | verified | writable | AlignContent: 整体对齐(Y轴) |
| `AlignItems` | 单行\|单列对齐 | `AlignItems` | `scalar` | `1` | verified | writable | AlignItems: 单行\|单列对齐 |
| `AutoLength` | 自动变长 | `AutoLength` | `scalar` | `` | verified | writable | AutoLength: 自动变长 |
| `FlexPadding` | 边距设置 | `FlexPaddingLeft, FlexPaddingRight, FlexPaddingTop, FlexPaddingBottom` | `multiple_keys` | `` | verified | writable | FlexPaddingLeft: （未知）; FlexPaddingRight: （未知）; FlexPaddingTop: （未知）; FlexPaddingBottom: （未知） |

## Handle

继承链：`Item -> Handle`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/Handle.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | writable | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | writable | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | writable | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | writable | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | writable | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefPath` | 引用ini文件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefNode` | 引用控件名 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefSize` | 大小 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `HandleType` | 容器类型 | `HandleType` | `scalar` | `0` | verified | writable | HandleType: 容器类型 |
| `RowReverse` | 子项由下至上排列 | `RowReverse` | `scalar` | `` | verified | writable | RowReverse: 子项由下至上排列 |
| `Align` | 行内对齐 | `HAlign, VAlign` | `multiple_keys` | `` | verified | writable | HAlign: 水平; VAlign: 垂直 |
| `ContentAlign` | 整体对齐 | `ContentVAlign` | `scalar` | `` | verified | writable | ContentVAlign: 垂直 |
| `PreviewCount` | 子项预览数量 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `RowInfo` | 行高 | `MinRowHeight, MaxRowHeight` | `multiple_keys` | `` | verified | writable | MinRowHeight: 最小; MaxRowHeight: 最大 |
| `RowSpacing` | 行间距 | `RowSpacing` | `scalar` | `0` | verified | writable | RowSpacing: 行间距 |
| `FirstItemPosType` | 首元素坐标方式 | `FirstItemPosType` | `scalar` | `0` | verified | writable | FirstItemPosType: 首元素坐标方式 |
| `ControlShow` | 控制子控件显隐 | `ControlShow` | `scalar` | `` | verified | writable | ControlShow: 控制子控件显隐 |
| `IgnoreInvisibleChild` | 忽略隐藏元素 | `IgnoreInvisibleChild` | `scalar` | `` | verified | writable | IgnoreInvisibleChild: 忽略隐藏元素 |
| `PixelScroll` | 遮罩 | `PixelScroll` | `scalar` | `` | verified | writable | PixelScroll: 遮罩 |
| `AlphaShap` | 开启遮罩半透 | `AlphaShap` | `scalar` | `` | verified | writable | AlphaShap: 开启遮罩半透 |
| `ShapTexture` | 主体遮罩路径 | `ShapTexture` | `scalar` | `` | verified | writable | ShapTexture: 主体遮罩路径 |
| `ShapTextureTop` | 滚动顶部遮罩 | `ShapTextureTop` | `scalar` | `` | verified | writable | ShapTextureTop: 滚动顶部遮罩 |
| `ShapTextureBottom` | 滚动底部遮罩 | `ShapTextureBottom` | `scalar` | `` | verified | writable | ShapTextureBottom: 滚动底部遮罩 |
| `ReverseMask` | 反向效果 | `ReverseMask` | `scalar` | `` | verified | writable | ReverseMask: 反向效果 |
| `$AppendString` | 富文本生成 | `$AppendString` | `scalar` | `` | verified | writable | $AppendString: 富文本生成 |
| `AppendStringType` | 富文本字符串表 | `AppendStringType` | `scalar` | `0` | verified | writable | AppendStringType: 富文本字符串表 |

## Image

继承链：`Item -> Image`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/Image.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | writable | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | writable | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | writable | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | writable | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | writable | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `Image` | 图像路径 | `Image` | `scalar` | `` | verified | writable | Image: 图像路径 |
| `Frame` | 帧数 | `Frame` | `scalar` | `0` | verified | writable | Frame: 帧数 |
| `ImageType` | 图像类型 | `ImageType` | `scalar` | `0` | verified | writable | ImageType: 图像类型 |
| `ImagePercent` | 百分比 | `ImagePercent` | `scalar` | `1` | verified | writable | ImagePercent: 百分比 |
| `TimeStartAngle` | 旋转起始角度 | `TimeStartAngle` | `scalar` | `0` | verified | writable | TimeStartAngle: 旋转起始角度 |
| `ImageRotate` | Rotate | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `Alpha` | alpha | `Alpha` | `scalar` | `255` | verified | writable | Alpha: alpha |
| `CommonAlpha` | 通用透明度 | `CommonAlpha` | `scalar` | `` | verified | writable | CommonAlpha: 通用透明度 |

## Item

继承链：`Item`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/Item.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | readonly | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | readonly | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | readonly | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | readonly | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | readonly | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | readonly | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | readonly | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | readonly | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | readonly | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | readonly | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | readonly | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | readonly | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | readonly | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | readonly | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | readonly | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | readonly | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | readonly | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | readonly | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | readonly | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | readonly | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | readonly | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | readonly | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | readonly | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | readonly | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | readonly | PivotX: X; PivotY: Y |

## Scene

继承链：`Item -> Scene`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/Scene.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | writable | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | writable | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | writable | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | writable | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | writable | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `RenderTerrain` | 渲染地形 | `RenderTerrain` | `scalar` | `True` | verified | writable | RenderTerrain: 渲染地形 |
| `RenderSky` | 渲染天空盒 | `RenderSky` | `scalar` | `True` | verified | writable | RenderSky: 渲染天空盒 |
| `EnableAlpha` | 打开alpha值 | `EnableAlpha` | `scalar` | `True` | verified | writable | EnableAlpha: 打开alpha值 |
| `EnableFrameMove` | 每帧渲染 | `EnableFrameMove` | `scalar` | `True` | verified | writable | EnableFrameMove: 每帧渲染 |

## SFX

继承链：`Item -> SFX`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/SFX.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | writable | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | writable | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | writable | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | writable | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | writable | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `SFXFile` | SFX文件路径 | `SFXFile` | `scalar` | `` | verified | writable | SFXFile: SFX文件路径 |
| `Loop` | 循环播放 | `Loop` | `scalar` | `` | verified | writable | Loop: 循环播放 |
| `EnableClearZ` | EnableClearZ | `EnableClearZ` | `scalar` | `` | verified | writable | EnableClearZ: （未知） |
| `Alpha` | alpha | `Alpha` | `scalar` | `255` | verified | writable | Alpha: alpha |
| `Scale` | scale | `Scale` | `scalar` | `1` | verified | writable | Scale: scale |
| `Angle` | angle | `Angle` | `scalar` | `0` | verified | writable | Angle: angle |

## Shadow

继承链：`Item -> Shadow`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/Shadow.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | writable | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | writable | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | writable | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | writable | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | writable | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `ShadowColor` | 阴影颜色 | `ShadowColor` | `scalar` | `` | verified | writable | ShadowColor: 阴影颜色 |
| `Alpha` | 阴影颜色Alpha | `Alpha` | `scalar` | `0` | verified | writable | Alpha: 阴影颜色Alpha |

## Text

继承链：`Item -> Text`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/Text.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | writable | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | writable | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | writable | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | writable | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | writable | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `MultiLine` | 多行显示 | `MultiLine` | `scalar` | `` | verified | writable | MultiLine: 多行显示 |
| `CenterEachRow` | 每行居中 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RichText` | 不让handle有控制权 | `RichText` | `scalar` | `` | verified | writable | RichText: 不让handle有控制权 |
| `AutoEtcInfo` | 显示不全 | `AutoEtc, AutoTip` | `multiple_keys` | `` | verified | writable | AutoEtc: 自动...; AutoTip: tip全显 |
| `ShowAll` | 全部显示 | `ShowAll` | `scalar` | `True` | verified | writable | ShowAll: 全部显示 |
| `MlAutoAdj` | 自动大小调整 | `MlAutoAdj` | `scalar` | `` | verified | writable | MlAutoAdj: 自动大小调整 |
| `Vertical` | 垂直排列 | `Vertical` | `scalar` | `` | verified | writable | Vertical: 垂直排列 |
| `VertLtoR` | 垂直从左到右排列 | `VertLtoR` | `scalar` | `` | verified | writable | VertLtoR: 垂直从左到右排列 |
| `RowSpacing` | 行距 | `RowSpacing` | `scalar` | `0` | verified | writable | RowSpacing: 行距 |
| `FontSpacing` | 字距 | `FontSpacing` | `scalar` | `0` | verified | writable | FontSpacing: 字距 |
| `Alpha` | alpha | `Alpha` | `scalar` | `255` | verified | writable | Alpha: alpha |
| `TextHAlign` | 行内对齐 | `HAlign` | `scalar` | `` | verified | writable | HAlign: 行内水平 |
| `TextVAlign` | 整体对齐 | `VAlign` | `scalar` | `` | verified | writable | VAlign: 垂直 |
| `FontScheme` | 字体方案 | `FontScheme` | `scalar` | `0` | verified | writable | FontScheme: 字体方案 |
| `FontColor` | 颜色 | `FontColor` | `scalar` | `` | verified | writable | FontColor: 颜色 |
| `OrgText` | 直接显示 | `OrgText` | `scalar` | `` | verified | writable | OrgText: 直接显示 |
| `$Text` | 文字内容 | `$Text` | `scalar` | `` | verified | writable | $Text: 文字内容 |
| `TableType` | 文字字符串表 | `TableType` | `scalar` | `0` | verified | writable | TableType: 文字字符串表 |

## TreeLeaf

继承链：`Item -> Handle -> TreeLeaf`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/IniItem/TreeLeaf.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `Point` | 坐标 | `Left, Top` | `multiple_keys` | `` | verified | writable | Left: X; Top: Y |
| `AutoSize` | 自动获取大小 | `Width, Height` | `multiple_keys` | `` | verified | writable | Width: 宽; Height: 高 |
| `PosType` | 定位坐标 | `PosType` | `scalar` | `0` | verified | writable | PosType: 定位坐标 |
| `HelpTools` | 便捷工具 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `ExportToLua` | 导出到脚本 | `ExportToLua` | `scalar` | `` | verified | writable | ExportToLua: 导出到脚本 |
| `AreaFile` | 区域 | `AreaFile` | `scalar` | `` | verified | writable | AreaFile: 区域 |
| `AreaShow` | 显示区域 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `Hover` | 悬停背景 | `Hover` | `scalar` | `` | verified | writable | Hover: 悬停背景 |
| `Link` | 链接 | `Link` | `scalar` | `` | verified | writable | Link: 链接 |
| `UnLoad` | 模板 | `UnLoad` | `scalar` | `` | verified | writable | UnLoad: 模板 |
| `EventID` | 事件ID | `EventID` | `scalar` | `` | verified | writable | EventID: 事件ID |
| `TweenliteCompose` | 动画名称 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `OrgTip` | 直接显示 | `OrgTip` | `scalar` | `` | verified | writable | OrgTip: 直接显示 |
| `$Tip` | Tip显示内容 | `$Tip` | `scalar` | `` | verified | writable | $Tip: Tip显示内容 |
| `StringTableType` | 文字字符串表 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `TipTableType` | Tip显示类型 | `TipTableType` | `scalar` | `0` | verified | writable | TipTableType: Tip显示类型 |
| `ShowTipType` | Tip显示位置 | `ShowTipType` | `scalar` | `0` | verified | writable | ShowTipType: Tip显示位置 |
| `TipBgPath` | Tip背景 | `TipBgPath` | `scalar` | `` | verified | writable | TipBgPath: Tip背景 |
| `TipBgFrame` | Tip背景帧数 | `TipBgFrame` | `scalar` | `0` | verified | writable | TipBgFrame: Tip背景帧数 |
| `TipBgAlpha` | Tip背景透明度 | `TipBgAlpha` | `scalar` | `0` | verified | writable | TipBgAlpha: Tip背景透明度 |
| `TipRichText` | 是否富文本 | `TipRichText` | `scalar` | `` | verified | writable | TipRichText: 是否富文本 |
| `AnchorDst` | 目标控件 | `AnchorDst` | `scalar` | `` | verified | writable | AnchorDst: 目标控件 |
| `AnchorArgs` | 锚点设置 | `AnchorArgs` | `csv` | `` | verified | writable | AnchorArgs: 锚点设置 |
| `StretchAnchorDst` | 目标控件 | `StretchAnchorDst` | `scalar` | `` | verified | writable | StretchAnchorDst: 目标控件 |
| `StretchAnchorArgs` | 边距设置 | `StretchAnchorArgs` | `csv` | `` | verified | writable | StretchAnchorArgs: 边距设置 |
| `GrowShrink` | 随父控件缩放 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexBasis` | 原始大小 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `AspectRatio` | 固定宽高比 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `FlexMinSize` | 最小尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMaxSize` | 最大尺寸 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `FlexMargin` | 边距设置 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `DataBinding` | 数据绑定 | `DataBinding` | `scalar` | `` | verified | writable | DataBinding: 数据绑定 |
| `DefaultState` | 默认状态 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `ControlState` | 状态列表 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `PivotRotate` | 旋转 | `PivotRotate` | `scalar` | `0` | verified | writable | PivotRotate: 旋转 |
| `PivotScale` | 锚点缩放 | `PivotScaleX, PivotScaleY` | `multiple_keys` | `1` | verified | writable | PivotScaleX: X; PivotScaleY: Y |
| `Pivot` | 锚点Pivot | `PivotX, PivotY` | `multiple_keys` | `0.5` | verified | writable | PivotX: X; PivotY: Y |
| `WndClassName` | 通用构造类名 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefPath` | 引用ini文件 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefNode` | 引用控件名 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `RefSize` | 大小 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `HandleType` | 容器类型 | `HandleType` | `scalar` | `0` | verified | writable | HandleType: 容器类型 |
| `RowReverse` | 子项由下至上排列 | `RowReverse` | `scalar` | `` | verified | writable | RowReverse: 子项由下至上排列 |
| `Align` | 行内对齐 | `HAlign, VAlign` | `multiple_keys` | `` | verified | writable | HAlign: 水平; VAlign: 垂直 |
| `ContentAlign` | 整体对齐 | `ContentVAlign` | `scalar` | `` | verified | writable | ContentVAlign: 垂直 |
| `PreviewCount` | 子项预览数量 | `（未解析）` | `unresolved` | `0` | unresolved | readonly |  |
| `RowInfo` | 行高 | `MinRowHeight, MaxRowHeight` | `multiple_keys` | `` | verified | writable | MinRowHeight: 最小; MaxRowHeight: 最大 |
| `RowSpacing` | 行间距 | `RowSpacing` | `scalar` | `0` | verified | writable | RowSpacing: 行间距 |
| `FirstItemPosType` | 首元素坐标方式 | `FirstItemPosType` | `scalar` | `0` | verified | writable | FirstItemPosType: 首元素坐标方式 |
| `ControlShow` | 控制子控件显隐 | `ControlShow` | `scalar` | `` | verified | writable | ControlShow: 控制子控件显隐 |
| `IgnoreInvisibleChild` | 忽略隐藏元素 | `IgnoreInvisibleChild` | `scalar` | `` | verified | writable | IgnoreInvisibleChild: 忽略隐藏元素 |
| `PixelScroll` | 遮罩 | `PixelScroll` | `scalar` | `` | verified | writable | PixelScroll: 遮罩 |
| `AlphaShap` | 开启遮罩半透 | `AlphaShap` | `scalar` | `` | verified | writable | AlphaShap: 开启遮罩半透 |
| `ShapTexture` | 主体遮罩路径 | `ShapTexture` | `scalar` | `` | verified | writable | ShapTexture: 主体遮罩路径 |
| `ShapTextureTop` | 滚动顶部遮罩 | `ShapTextureTop` | `scalar` | `` | verified | writable | ShapTextureTop: 滚动顶部遮罩 |
| `ShapTextureBottom` | 滚动底部遮罩 | `ShapTextureBottom` | `scalar` | `` | verified | writable | ShapTextureBottom: 滚动底部遮罩 |
| `ReverseMask` | 反向效果 | `ReverseMask` | `scalar` | `` | verified | writable | ReverseMask: 反向效果 |
| `$AppendString` | 富文本生成 | `$AppendString` | `scalar` | `` | verified | writable | $AppendString: 富文本生成 |
| `AppendStringType` | 富文本字符串表 | `AppendStringType` | `scalar` | `0` | verified | writable | AppendStringType: 富文本字符串表 |
| `IconImage` | 树叶图像 | `IconImage` | `scalar` | `` | verified | writable | IconImage: 树叶图像 |
| `CollapseIconFrame` | 加号帧 | `CollapseIconFrame` | `scalar` | `-1` | verified | writable | CollapseIconFrame: 加号帧 |
| `ExpandIconFrame` | 减号帧 | `ExpandIconFrame` | `scalar` | `-1` | verified | writable | ExpandIconFrame: 减号帧 |
| `key` | 加减号自动获得大小 | `（未解析）` | `unresolved` | `` | unresolved | readonly |  |
| `IconSize` | 图标大小 | `IconWidth, IconHeight` | `multiple_keys` | `` | verified | writable | IconWidth: 宽; IconHeight: 高 |
| `AlwaysNode` | 总是显示节点图 | `AlwaysNode` | `scalar` | `` | verified | writable | AlwaysNode: 总是显示节点图 |
| `ShowLine` | 显示连线 | `ShowLine` | `scalar` | `` | verified | writable | ShowLine: 显示连线 |
| `LineColor` | 颜色 | `LineColor` | `scalar` | `` | verified | writable | LineColor: 颜色 |
| `IndentWidth` | 单位缩进宽 | `IndentWidth` | `scalar` | `0` | verified | writable | IndentWidth: 单位缩进宽 |
| `Indent` | 缩进数 | `Indent` | `scalar` | `0` | verified | writable | Indent: 缩进数 |

## Animation

继承链：`Animation`
来源：`UIEditor_WPF/Application/JX3UIEditor/resources/Data/Animation.ini`

| 编辑器属性Key | 中文名 | 实际运行时Key | 存储方式 | 编辑器默认值 | 映射状态 | 写入权限 | 子键中文路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `m_Visible` | 显隐 | `（未解析）` | `unresolved` | `` | editor_only | readonly |  |
| `m_IsAbs` | 是否是绝对坐标 | `（未解析）` | `unresolved` | `` | editor_only | readonly |  |
| `m_Position` | 坐标 | `（未解析）` | `unresolved` | `` | editor_only | readonly |  |
| `m_Scale` | 缩放 | `（未解析）` | `unresolved` | `` | editor_only | readonly |  |
| `m_Rotation` | 旋转 | `（未解析）` | `unresolved` | `` | editor_only | readonly |  |
| `m_Fade` | 透明的 | `（未解析）` | `unresolved` | `` | editor_only | readonly |  |
| `m_LoadImage` | 图片切换 | `（未解析）` | `unresolved` | `` | editor_only | readonly |  |

## 运行时专用键

| Key | 读取 API | 函数 | 缺省参数 | 来源 |
| --- | --- | --- | --- | --- |
| `StateCount` | `GetInteger` | `InitWndStateControl` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:526` |
| `AniID` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:661` |
| `AniSPercentX` | `GetFloat` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:665` |
| `AniSPercentY` | `GetFloat` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:666` |
| `AniDelayTime` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:667` |
| `AniCalcByTwoPoint` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:668` |
| `AniEPercentX` | `GetFloat` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:671` |
| `AniEPercentY` | `GetFloat` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:672` |
| `AniScale` | `GetFloat` | `InitRawWndWindow` | `1.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:676` |
| `AniRotate` | `GetFloat` | `InitRawWndWindow` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:677` |
| `Width` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:690` |
| `Height` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:691` |
| `Left` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:692` |
| `Top` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:693` |
| `PivotX` | `GetFloat` | `InitRawWndWindow` | `0.5f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:699` |
| `PivotY` | `GetFloat` | `InitRawWndWindow` | `0.5f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:700` |
| `PivotScaleX` | `GetFloat` | `InitRawWndWindow` | `1.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:703` |
| `PivotScaleY` | `GetFloat` | `InitRawWndWindow` | `1.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:704` |
| `Disable` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:710` |
| `SelfHoldMouseHover` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:722` |
| `MBStatus` | `GetString` | `InitRawWndWindow` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:765` |
| `Tween` | `GetString` | `InitRawWndWindow` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:799` |
| `TweenName` | `GetString` | `InitRawWndWindow` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:805` |
| `RefWidth` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:844` |
| `RefHeight` | `GetInteger` | `InitRawWndWindow` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:845` |
| `DragAreaLeft` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:981` |
| `DragAreaTop` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:982` |
| `DragAreaWidth` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:983` |
| `DragAreaHeight` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:984` |
| `FollowMouseOffsetX` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:990` |
| `FollowMouseOffsetY` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:991` |
| `RenderSampling` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1009` |
| `ViewLevel` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1024` |
| `ViewMutex` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1027` |
| `ViewMutexKey` | `GetString` | `InitWndFrame` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1033` |
| `BackGround` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1036` |
| `ItemCount` | `GetInteger` | `InitWndFrame` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1048` |
| `CloseAnimateTarget` | `GetString` | `InitWndFrame` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1066` |
| `NormalFont` | `GetInteger` | `InitWndButton` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1144` |
| `MouseOverFont` | `GetInteger` | `InitWndButton` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1145` |
| `MouseDownFont` | `GetInteger` | `InitWndButton` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1146` |
| `DisableFont` | `GetInteger` | `InitWndButton` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1147` |
| `NormalGroup` | `GetInteger` | `InitWndButton` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1150` |
| `MouseOverGroup` | `GetInteger` | `InitWndButton` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1151` |
| `MouseDownGroup` | `GetInteger` | `InitWndButton` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1152` |
| `DisableGroup` | `GetInteger` | `InitWndButton` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1153` |
| `SfxNormal` | `GetString` | `InitWndButton` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1158` |
| `SfxMouseOver` | `GetString` | `InitWndButton` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1160` |
| `SfxMouseDown` | `GetString` | `InitWndButton` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1162` |
| `SfxDisable` | `GetString` | `InitWndButton` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1164` |
| `ImageRelX` | `GetFloat` | `InitWndButton` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1168` |
| `ImageRelY` | `GetFloat` | `InitWndButton` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1169` |
| `ImageWidth` | `GetFloat` | `InitWndButton` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1170` |
| `ImageHeight` | `GetFloat` | `InitWndButton` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1171` |
| `CheckFont` | `GetInteger` | `InitWndCheckBox` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1310` |
| `UncheckFont` | `GetInteger` | `InitWndCheckBox` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1311` |
| `MouseDownFont` | `GetInteger` | `InitWndCheckBox` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1312` |
| `MouseOverFont` | `GetInteger` | `InitWndCheckBox` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1313` |
| `DisableFont` | `GetInteger` | `InitWndCheckBox` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1314` |
| `UnCheckAndEnable` | `GetInteger` | `InitWndCheckBox` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1318` |
| `CheckAndEnable` | `GetInteger` | `InitWndCheckBox` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1319` |
| `UnCheckAndDisable` | `GetInteger` | `InitWndCheckBox` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1320` |
| `CheckAndDisable` | `GetInteger` | `InitWndCheckBox` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1321` |
| `Checking` | `GetInteger` | `InitWndCheckBox` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1322` |
| `UnChecking` | `GetInteger` | `InitWndCheckBox` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1323` |
| `CheckedAndEnableWhenMouseOver` | `GetInteger` | `InitWndCheckBox` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1324` |
| `UnCheckedAndEnableWhenMouseOver` | `GetInteger` | `InitWndCheckBox` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1325` |
| `CheckedAndDisableWhenMouseOver` | `GetInteger` | `InitWndCheckBox` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1326` |
| `UnCheckedAndDisableWhenMouseOver` | `GetInteger` | `InitWndCheckBox` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1327` |
| `SfxUnCheckAndEnable` | `GetString` | `InitWndCheckBox` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1337` |
| `SfxCheckAndEnable` | `GetString` | `InitWndCheckBox` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1339` |
| `SfxUnCheckAndDisable` | `GetString` | `InitWndCheckBox` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1341` |
| `SfxCheckAndDisable` | `GetString` | `InitWndCheckBox` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1343` |
| `SfxChecking` | `GetString` | `InitWndCheckBox` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1345` |
| `SfxUnChecking` | `GetString` | `InitWndCheckBox` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1347` |
| `SfxUnCheckAndEnableOver` | `GetString` | `InitWndCheckBox` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1349` |
| `SfxCheckAndEnableOver` | `GetString` | `InitWndCheckBox` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1351` |
| `SfxUnCheckAndDisableOver` | `GetString` | `InitWndCheckBox` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1353` |
| `SfxCheckAndDisableOver` | `GetString` | `InitWndCheckBox` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1355` |
| `ImageRelX` | `GetFloat` | `InitWndCheckBox` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1359` |
| `ImageRelY` | `GetFloat` | `InitWndCheckBox` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1360` |
| `ImageWidth` | `GetFloat` | `InitWndCheckBox` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1361` |
| `ImageHeight` | `GetFloat` | `InitWndCheckBox` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1362` |
| `PaddingLeft` | `GetFloat` | `InitWndEdit` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1638` |
| `PaddingRight` | `GetFloat` | `InitWndEdit` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1639` |
| `PaddingTop` | `GetFloat` | `InitWndEdit` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1640` |
| `PaddingBottom` | `GetFloat` | `InitWndEdit` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1641` |
| `PlaceholderAlpha` | `GetInteger` | `InitWndEdit` | `255` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1675` |
| `PlaceholderVAlign` | `GetInteger` | `InitWndEdit` | `1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1677` |
| `PlaceholderHAlign` | `GetInteger` | `InitWndEdit` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1679` |
| `PlaceholderLeft` | `GetFloat` | `InitWndEdit` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1681` |
| `PlaceholderTop` | `GetFloat` | `InitWndEdit` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1683` |
| `PlaceholderFontColor` | `GetString` | `InitWndEdit` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1685` |
| `HAlign` | `GetInteger` | `InitWndEdit` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1707` |
| `VAlign` | `GetInteger` | `InitWndEdit` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1710` |
| `ContentVAlign` | `GetInteger` | `InitWndEdit` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1713` |
| `MinimapType` | `GetInteger` | `InitWndMinimap` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1783` |
| `image` | `GetString` | `InitWndMinimap` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1786` |
| `selfframe` | `GetInteger` | `InitWndMinimap` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1790` |
| `defaulttexture` | `GetString` | `InitWndMinimap` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1793` |
| `Yaw` | `GetFloat` | `InitWndSFX` | `0.0f` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1895` |
| `Movie` | `GetString` | `InitWndMovie` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:1928` |
| `PopupMethod` | `GetInteger` | `InitWndWebCef` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2000` |
| `IsFixedSize` | `GetInteger` | `InitWndWebCef` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2002` |
| `CustomScrollBar` | `GetInteger` | `InitWndWebCef` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2004` |
| `HAlign` | `GetInteger` | `InitRawWndContainer` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2160` |
| `VAlign` | `GetInteger` | `InitRawWndContainer` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2163` |
| `FlexPaddingLeft` | `GetFloat` | `InitRawWndFlexContainer` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2216` |
| `FlexPaddingTop` | `GetFloat` | `InitRawWndFlexContainer` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2217` |
| `FlexPaddingRight` | `GetFloat` | `InitRawWndFlexContainer` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2218` |
| `FlexPaddingBottom` | `GetFloat` | `InitRawWndFlexContainer` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2219` |
| `NormalFrame` | `GetInteger` | `InitWndListNode` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2402` |
| `MouseOverFrame` | `GetInteger` | `InitWndListNode` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2403` |
| `MouseDownFrame` | `GetInteger` | `InitWndListNode` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2404` |
| `SelectedFrame` | `GetInteger` | `InitWndListNode` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2405` |
| `IconLeft` | `GetInteger` | `InitWndTreeNode` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2499` |
| `IconTop` | `GetInteger` | `InitWndTreeNode` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2500` |
| `IconWidth` | `GetInteger` | `InitWndTreeNode` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2503` |
| `IconHeight` | `GetInteger` | `InitWndTreeNode` | `0` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2504` |
| `ExpandFrame` | `GetInteger` | `InitWndTreeNode` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2507` |
| `CollapseFrame` | `GetInteger` | `InitWndTreeNode` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2508` |
| `MouseOverFrame` | `GetInteger` | `InitWndTreeNode` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2509` |
| `MouseDownFrame` | `GetInteger` | `InitWndTreeNode` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2510` |
| `SelectedFrame` | `GetInteger` | `InitWndTreeNode` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2511` |
| `DisableFrame` | `GetInteger` | `InitWndTreeNode` | `-1` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2512` |
| `._WndType` | `GetString` | `CreateWndWindow` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2627` |
| `._WndType` | `GetString` | `CreateWndOrHandle` | `""` | `KGUI/driver/buildagent/IniWndBuilder.cpp:2762` |
| `StateCount` | `GetInteger` | `InitItemStateControl:KItemNullData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1647` |
| `AniID` | `GetInteger` | `DecodeItem:KItemNullData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1721` |
| `AniSPercentX` | `GetFloat` | `DecodeItem:KItemNullData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1726` |
| `AniSPercentY` | `GetFloat` | `DecodeItem:KItemNullData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1727` |
| `AniDelayTime` | `GetInteger` | `DecodeItem:KItemNullData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1728` |
| `AniCalcByTwoPoint` | `GetInteger` | `DecodeItem:KItemNullData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1729` |
| `AniEPercentX` | `GetFloat` | `DecodeItem:KItemNullData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1732` |
| `AniEPercentY` | `GetFloat` | `DecodeItem:KItemNullData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1733` |
| `AniScale` | `GetFloat` | `DecodeItem:KItemNullData` | `1.0f` | `KGUI/driver/buildagent/decoder.cpp:1737` |
| `AniRotate` | `GetFloat` | `DecodeItem:KItemNullData` | `0.0f` | `KGUI/driver/buildagent/decoder.cpp:1738` |
| `Left` | `GetInteger` | `DecodeItem:KItemNullData` | `INT_MIN` | `KGUI/driver/buildagent/decoder.cpp:1742` |
| `Top` | `GetInteger` | `DecodeItem:KItemNullData` | `INT_MIN` | `KGUI/driver/buildagent/decoder.cpp:1744` |
| `Width` | `GetInteger` | `DecodeItem:KItemNullData` | `INT_MIN` | `KGUI/driver/buildagent/decoder.cpp:1746` |
| `Height` | `GetInteger` | `DecodeItem:KItemNullData` | `INT_MIN` | `KGUI/driver/buildagent/decoder.cpp:1751` |
| `PivotX` | `GetFloat` | `DecodeItem:KItemNullData` | `0.5f` | `KGUI/driver/buildagent/decoder.cpp:1763` |
| `PivotY` | `GetFloat` | `DecodeItem:KItemNullData` | `0.5f` | `KGUI/driver/buildagent/decoder.cpp:1765` |
| `PivotScaleX` | `GetFloat` | `DecodeItem:KItemNullData` | `1.0f` | `KGUI/driver/buildagent/decoder.cpp:1768` |
| `PivotScaleY` | `GetFloat` | `DecodeItem:KItemNullData` | `1.0f` | `KGUI/driver/buildagent/decoder.cpp:1770` |
| `DisableScale` | `GetInteger` | `DecodeItem:KItemNullData` | `INT_MIN` | `KGUI/driver/buildagent/decoder.cpp:1779` |
| `Script` | `GetString` | `DecodeItem:KItemNullData` | `""` | `KGUI/driver/buildagent/decoder.cpp:1831` |
| `IntPos` | `GetInteger` | `DecodeItem:KItemNullData` | `INT_MIN` | `KGUI/driver/buildagent/decoder.cpp:1852` |
| `MBStatus` | `GetString` | `DecodeItem:KItemNullData` | `""` | `KGUI/driver/buildagent/decoder.cpp:1888` |
| `Gray` | `GetInteger` | `DecodeItem:KItemNullData` | `-1` | `KGUI/driver/buildagent/decoder.cpp:1905` |
| `Tween` | `GetString` | `DecodeItem:KItemNullData` | `""` | `KGUI/driver/buildagent/decoder.cpp:1908` |
| `TweenName` | `GetString` | `DecodeItem:KItemNullData` | `""` | `KGUI/driver/buildagent/decoder.cpp:1909` |
| `HAlign` | `GetInteger` | `DecodeItem:KItemTextData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1947` |
| `VAlign` | `GetInteger` | `DecodeItem:KItemTextData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1949` |
| `AutoEtc` | `GetInteger` | `DecodeItem:KItemTextData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1953` |
| `AutoTip` | `GetInteger` | `DecodeItem:KItemTextData` | `0` | `KGUI/driver/buildagent/decoder.cpp:1955` |
| `Reverse` | `GetInteger` | `DecodeItem:KItemAnimateData` | `0` | `KGUI/driver/buildagent/decoder.cpp:2132` |
| `Index` | `GetInteger` | `DecodeItem:KItemBoxData` | `-1` | `KGUI/driver/buildagent/decoder.cpp:2181` |
| `GrayIcon` | `GetInteger` | `DecodeItem:KItemBoxData` | `-1` | `KGUI/driver/buildagent/decoder.cpp:2186` |
| `MinRowHeight` | `GetInteger` | `DecodeItem:KItemHandleData` | `INT_MIN` | `KGUI/driver/buildagent/decoder.cpp:2209` |
| `MaxRowHeight` | `GetInteger` | `DecodeItem:KItemHandleData` | `INT_MIN` | `KGUI/driver/buildagent/decoder.cpp:2211` |
| `HAlign` | `GetInteger` | `DecodeItem:KItemHandleData` | `0` | `KGUI/driver/buildagent/decoder.cpp:2246` |
| `VAlign` | `GetInteger` | `DecodeItem:KItemHandleData` | `0` | `KGUI/driver/buildagent/decoder.cpp:2248` |
| `ContentVAlign` | `GetInteger` | `DecodeItem:KItemHandleData` | `0` | `KGUI/driver/buildagent/decoder.cpp:2250` |
| `IconWidth` | `GetInteger` | `DecodeItem:KItemTreeLeafData` | `0` | `KGUI/driver/buildagent/decoder.cpp:2312` |
| `IconHeight` | `GetInteger` | `DecodeItem:KItemTreeLeafData` | `0` | `KGUI/driver/buildagent/decoder.cpp:2317` |
| `Yaw` | `GetFloat` | `DecodeItem:KItemSFXData` | `0.0f` | `KGUI/driver/buildagent/decoder.cpp:2368` |
| `FlexPaddingLeft` | `GetFloat` | `DecodeItem:KItemFlexHandleData` | `0` | `KGUI/driver/buildagent/decoder.cpp:2412` |
| `FlexPaddingTop` | `GetFloat` | `DecodeItem:KItemFlexHandleData` | `0` | `KGUI/driver/buildagent/decoder.cpp:2413` |
| `FlexPaddingRight` | `GetFloat` | `DecodeItem:KItemFlexHandleData` | `0` | `KGUI/driver/buildagent/decoder.cpp:2414` |
| `FlexPaddingBottom` | `GetFloat` | `DecodeItem:KItemFlexHandleData` | `0` | `KGUI/driver/buildagent/decoder.cpp:2415` |
| `ScrollHandle` | `GetString` | `BindScrollHandle` | `""` | `KGUI/driver/buildagent/decoder.cpp:2813` |
