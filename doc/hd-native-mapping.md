# HD 工程的 INI 属性映射

目标制作工程为 `JX3Client/Tools/CocosCreator/project_hd`。转换器使用目标工程已有的组件。静态的尺寸、颜色、图片或文字仍保存在 Prefab 中，不能复现的动态行为记录在转换报告里。

## 文字的字体方案和颜色

普通 TTF 文字可同时保存静态 Label 和 `cc.LabelExt` 上的字体方案。源 `FontScheme` 对应目标方案编号，显式 `FontColor` 对应目标颜色表中的名称。转换时核对目标表和字体资源。只有源数据明确指定了颜色，才写入命名颜色覆盖。

例如端游 `TeachingTip.ini` 的 `Text_CoverBag` 使用方案 `22` 和颜色 `yellow2`。制作端可在已有 `cc.LabelExt` 上检查这两项。游戏导出文件里的 `fontScheme.schemeId` 是整数编号，`colorOverride` 是目标颜色表解析出的 RGBA。

## 普通按钮

源 `WndButton` 节点持有 `cc.Button`，目标工程支持时还持有 `cc.ButtonExt`。Button 的 Target 指向直属子节点 `Image_Bg`，状态贴图由该节点上的 `cc.Sprite` 和适用的 `cc.SpriteExt` 显示。无可用状态图时仍保留空的 Target。若源子节点已占用 `Image_Bg`，工具给生成的节点名追加下划线，Target 引用生成的节点。

普通按钮和勾选框的 INI `Alpha` 写入 Target 节点的 `Opacity`，缺省为 255。控件主节点的 `Opacity` 为 255，文字和其他内容按各自节点的透明度显示。例如 `Alpha=0` 时，所有状态的底图都完全透明，已启用的控件仍可点击。

若按钮已有可映射的尺寸跟随，铺满按钮的背景通过原生 Widget 随相应轴调整。源 INI 显式指定的图片尺寸和偏移按原绘图框保留。

`WndButton` 和 `WndCheckBox` 下任意层级的 Handle、文字、图片、动画等 Item 即使声明了点击或悬停事件，也不额外生成 `cc.Button`。文字保留在原节点上。子树内显式声明的按钮和勾选框仍分别生成 `cc.Button` 和 `cc.Toggle`。控件以外的 Item 沿用原来的事件转换规则。

勾选「哑窗口」且直属 Handle 勾选「鼠标事件区域」时，按钮采用直属 Handle 的有效矩形作为点击区域，包括 Handle 相对按钮的偏移。嵌套 Item 的区域不参与计算。按钮图片、Handle 和文字仍按原来的位置显示。`EventID` 是位掩码，「鼠标事件区域」对应 512，可以与其他事件组合。「鼠标进入离开」对应 256，单独勾选时使用原按钮矩形。

映射成功后，按钮和勾选框的锚点统一为 `(0.5, 0.5)`。节点移到点击区域中心，直属子节点反向平移，保留原绘制位置。例如 `SystemMenu_Left.ini` 的 `Btn_Friend` 使用 `Handle_Char` 的 52×47 点击区域，按钮坐标为 `(4, -7.5)`，36×36 的 `Image_Bg` 在按钮内的坐标为 `(-4, 2.5)`。转换时会补偿已有的旋转和缩放，运行时再旋转或缩放按钮时以点击区域中心为轴。

例如 `SystemMenu_Left.ini` 的 `Btn_VoiceHall` 保留一个 Button，三个语音状态 Handle 和 `Animate_CurrentChannel` 均只显示内容。报告的 `visualBindings.<子项名>.itemEvents` 记录所属控件 `controlOwner`、源事件掩码和未映射的事件位。独立事件、悬停提示或 Lua 回调需要业务脚本处理。动画的「当前房间」提示保存在 `sourceTip`，可通过 `item_events_partial` 告警定位。

转换报告的 `visualBindings.<按钮名>.handleHitArea` 记录源 Handle、映射结果及居中前按钮局部坐标系中的矩形。遇到父 Layout 重排、遮罩裁剪等几何冲突时，工具保留静态布局并报告原因。由运行时改变尺寸的 Handle 以转换时的矩形为准。

转换忽略 `WndButton` 的「标准帧」`Frame`。按钮背景使用独立图片或 UITex 状态组。仅靠 `Frame` 提供帧号的按钮仍会保留交互，且不会为该帧生成 `cc.Sprite`。

普通按钮的组号 `-1` 跳过底图绘制，可用目标已有的透明帧表达。组号超过实际组数时，还须确认图为非分块普通模式，且源纹理左上角透明。例如 `LoginPassword/Btn_OK` 的 `DisableGroup=999` 使用透明禁用底图，并保留正常态底图和禁用字体。报告的 `transparentButtonStates` 记录对应组号和资源。

HD 普通按钮在 `cc.Button` 上保存文字目标、四态字体及状态特效。旧 INI 的 `NormalFont`、`MouseOverFont`、`MouseDownFont`、`DisableFont` 分别对应常态、悬停、按下和禁用。旧客户端会修改按钮自身 Handle 里每个直接文字项，而 HD 按钮只有一个文字目标。因此，仅在能确定唯一文字项及其 TTF Label 时绑定。转换后可检查导出数据的 `transObject.labelTarget` 和 `fontSchemes`。

`SfxNormal`、`SfxMouseOver`、`SfxMouseDown`、`SfxDisable` 的值是 Handle 内的特效项名称。特效文件仍由原来生成的 `cc.SFX` 持有。按钮通过节点引用指定每个状态使用的特效。目标不明确或缺少特效资源路径时，该槽留空并记录原因。旧客户端进入未配置状态时可能继续显示上一个特效，游戏端对空槽的播放表现需实机核对。

## 窗口拖动区域

`WndFrame` 设置 `IsCustomDragable=1` 且热区宽高均大于零时，转换器生成名为 `<窗口名>_dragArea` 的直接子节点。热区在该窗口的直接子节点中忽略大小写查重，每次冲突在末尾追加一个下划线。`DragAreaLeft`、`DragAreaTop` 是相对窗口左上角的偏移，`DragAreaWidth`、`DragAreaHeight` 是热区尺寸。例如 `NewPet` 的热区左距为 26，顶距为 0，尺寸为 1145 × 50，即使超过窗口右边缘也保留原值。

热区使用无贴图、无点击过渡的 `cc.Button`，排在窗口已有子节点下层，使重叠的关闭按钮优先接收点击。支持目标拖动的 DX 会在该 Button 上添加 `cc.ButtonTargetDrag`。根窗口与嵌套窗口的“拖动目标”均显式引用当前预制的根节点。报告的 `visualBindings.<窗口名>.frameDrag` 给出热区名、有效目标和映射状态。游戏导出时根 LuaBind 的要求见 [DX 拖动条件和用法](dx-feature-integration.md#31-窗口拖动目标)。

## 百分比图像

以下八种 `ImageType` 均使用 `cc.Sprite` 的「填充」类型（`_type=3`），不改变节点尺寸和点击区域。表中 `p` 为 `ImagePercent`，缺省为 1，取值限制在 0 到 1 之间。动画按对应的直线填充方向读取 `AnimatePercent`。

| ImageType | 进度增加时的效果 | 填充类型 | 填充起点 | 填充范围 |
| --- | --- | --- | --- | --- |
| 1 | 从左到右显示 | 水平 | 0 | p |
| 2 | 从右到左显示 | 水平 | 1 − p | p |
| 3 | 从上到下显示 | 垂直 | 1 − p | p |
| 4 | 从下到上显示 | 垂直 | 0 | p |
| 5 | 顺时针隐藏 | 径向 | s | 1 − p |
| 13 | 顺时针显示 | 径向 | s | −p |
| 14 | 逆时针隐藏 | 径向 | s | p − 1 |
| 15 | 逆时针显示 | 径向 | s | p |

径向填充的中心为 `(0.5, 0.5)`。KGUI 的 `TimeStartAngle` 从正上方起算，顺时针为正，单位是弧度，缺省为 0。Creator 从正右方起算，逆时针为正，单位是圈。因此起点 `s = (0.25 - TimeStartAngle / (2π)) mod 1`。隐藏模式从同一起点沿相反方向画出剩余区域。换算依据为 KGUI 的 `kpaintengine.cpp` 中的 `FillImagePartTypeTimer` 和 Creator 的 `radial-filled.js`。

例如 `Playerbar.ini` 的 `Image_ACSJProgress` 是类型 15，起点为 0.25（正上方），缺省范围为 1（整图）。将范围设为 0.25 时，只显示左上四分之一。转换器只写静态初值。业务脚本更新进度时可按表重新计算范围，类型 2、3 还要同步更新起点。

**HD 游戏导出限制**　当前 `creator-luacpp-support` 的 `Sprite.js` 和 `CreatorReader.fbs` 未传递 `fillStart`。Prefab 会保留正确的起点。目标导出器未确认支持此字段时，非零起点的节点会在转换报告中标记为 `sprite_fill_start_not_exported`。满图时可能看不出差异，建议在部分填充时检查游戏端方向。

## 图片毛玻璃

HD 转换器为以下四种 `ImageType` 启用 `cc.SpriteExt` 的「实时背景模糊」。`bBackgroundBlur=true` 写在实际绘图的 Sprite 节点上。HD 按贴图透明度，在半透明区域显示模糊后的场景和下层 UI。

| ImageType | Prefab 中的图片 | 切片边距 |
| --- | --- | --- |
| 16 | 普通毛玻璃（Simple） | 无 |
| 17 | 九宫毛玻璃（Sliced） | 左、右、上、下 |
| 18 | 左中右三宫毛玻璃（Sliced） | 左、右 |
| 19 | 上中下三宫毛玻璃（Sliced） | 上、下 |

切片边距由 SpriteFrame 共享。同一帧同时用于横、纵三宫时，资源保留两个方向的边距，两个节点都启用实时模糊，报告通过 `sprite_slice_borders_mismatch` 列出各节点期望值和实际值。Creator 使用整数像素边距，原图尺寸不能被三等分时，分界位置可能与旧版略有差异。切片目标较小、旧版分块 UITex 或独立贴图的绘制方式会影响轮廓，这些情况也记录在转换报告中。

目标不支持背景模糊或贴图帧缺失时，报告通过 `sprite_mode_partial` 说明原因。类型 16 的分块 UITex 沿用旧版普通绘制；类型 17–19 在贴图帧可用时保留切片和模糊。

## 物品格图标

`Box` 保留节点和布局，图标由客户端在运行时设置。转换器跳过 Box 图标资源，在报告中保留源 `IconID`。普通 `Image` 的 `Image=FromIconID` 仍会解析并绑定图标。

## 实心可拉伸色块 Shadow

转换器按 `UILock/Handle_Total/Shadow_Default` 的做法，在原节点上创建九宫拉伸（Sliced）、自定义尺寸（Custom）的 `cc.Sprite`。底图复用 `UIAtlas/UItimate/UICommon/PanelBg.plist` 中的纯白帧 `UItimate_UICommon_PanelBg_maobolitongyong.png`，绑定前校验像素和资源引用。宽高沿用 INI，在 Creator 中可直接修改节点颜色或尺寸。

`ShadowColor` 按源颜色表解析为节点 RGB，缺省为黑色，未知色名回退黑色并告警。`Alpha` 写入节点透明度，缺省为 128。例如 `UILock.ini` 的 `Shadow_Default` 初始为 200×200、黑色、透明度 70。转换报告的 `shadowFill` 记录源属性、RGB、透明度和实际用到的帧。

白帧缺失或校验失败时，黑色矩形可沿用已验证的 `Texture/UItimate/UIMask/Null_Black.png` 并报告回退。其他缺少合适填充帧的节点保留布局和源属性并告警。旧 Lua 的动态绘图仍由业务脚本承接。

## 勾选框

勾选框与[普通按钮](#普通按钮)共用子项事件和热区规则。勾选框节点上的 `cc.Toggle` 接收点击，下方各层 Item 均不额外生成 Button。勾选框启用「哑窗口」且直属 Handle 的 `EventID` 含「鼠标事件区域」位（512）时，Toggle 采用 Handle 的矩形和偏移，底图与文字保留原绘制位置。组合值 768 使用同一热区，单独勾选「鼠标进入离开」（256）或关闭「哑窗口」时使用勾选框原来的点击范围。

转换报告在 `visualBindings.<勾选框名>.handleHitArea` 中记录映射结果。多个直属 Handle 同时声明热区、矩形尺寸无效或布局冲突时，保留原点击范围并记录原因。直属 Handle 的 `itemEvents` 记录源鼠标事件掩码及未实现位，旧 Lua 业务回调需在目标工程中绑定。

`WndCheckBox` 使用 `cc.Toggle` 保存未勾选、已勾选两套常态、悬停、按下和禁用贴图。Toggle 的 Target 指向直属子节点 `Image_Bg`，该节点承载 Sprite 和 INI `Alpha`。点击矩形由 Toggle 节点确定。只有八个状态均有可解析的 SpriteFrame 时才启用八态切换。INI 中省略的组使用 UITex 的第 0 组。多帧组使用首帧并报告；独立的禁用悬停图与禁用图不同时也会报告。勾选框初始显示帧单独根据勾选及禁用状态选择。

页签的越界禁用组可用已有透明 SpriteFrame 表示，前提是源图已验证会绘制成透明结果。转换器优先在已暂存的图集中核对透明帧，该图集尚未暂存时从目标工程读取。

DX r6191 的五态字体字段写在 `cc.Toggle`，仅支持旧字段的 DX 写在同节点的 `cc.ButtonExt`。`CheckFont` 对应已选常态，报告中的 `toggleFonts.owner` 标明实际持有者。勾选框的状态特效由 `cc.Toggle` 引用。两个额外的禁用悬停特效只有与对应禁用态等价时才能合并。报告的 `visualBindings` 记录各状态来自哪个 INI 字段。

## 字符串表和多语言

查表文字在同一个 Label 节点上生成 `cc.Localization`。交互文字使用其实际显示文字的子节点。公共表来自 `TableType=0`，私表来自 `TableType=1` 和本界面的 `StringTable`。工具同时核对源表词条、目标基准表词条及本次转换显示的文案。导出结果包含基础文案及 `textRef.tablePath`、`textRef.key`，其它语种交给目标工程原有机制处理。

字面文本、空文字保留原样。缺键、目标文案变化、无法等价显示的标记，以及导出时会被合并为静态字符串的 EditBox 输入和占位文字，保留静态结果。可在报告中查找 `hd_localization_static`。目标基准表优先使用 TXT，同名 TXT 缺失时按目标规则读取 KBT；生成计划也记录这项文件优先关系。

可等价转换的富文本词条使用 `cc.RichText + cc.Localization`。Button 和 Toggle 的查表提示通过控件自身保存表和词条。三类引用在最终预制上合并计数，超过五张时生成前列出表和节点。普通按钮的位图热区、提示状态差异和图片全局透明度规则见 [DX 新增属性映射](dx-feature-integration.md#3-新增属性映射)。

## 跨节点挂靠

转换器按旧 INI 的路径查找位置目标 `AnchorDst`，使用同一个布局快照核对两个节点的位置，再在精简后的 Prefab 中设置 `cc.Widget._target`。支持明确的兄弟节点、跨分支目标和父挂子孙。对单边锚点只设置相应轴。父挂子孙时，位置 Widget 保存源节点自身的局部设计坐标和尺寸作为 `_descendantBaseline`。

对于 `AutoSize=1` 的图片，旧客户端按实际图帧尺寸挂靠。若预览按 INI 声明宽高算出了锚点位置，转换器会核对位置来源、帧尺寸及声明宽高能否复现该位置，再用实际帧尺寸计算初始坐标。报告中的 `frameAnchorOffset` 记录相对源预览的位移，向右、向下为正。例如 `MessageBox.ini` 的上下装饰都挂靠同级 `Image_Bg`。上装饰相对背景上边居中右移 80，下装饰相对背景下边居中。Creator 中这类位置 Widget 使用 `ALWAYS`，背景在两次窗口缩放之间移动或改变尺寸时，装饰也会更新。

转换时，普通控件的位置和尺寸取自静态 INI 布局。比如 `LoginPassword/WndKeyboard` 的父节点是 `LoginPassword`，其 `AnchorDst=../WndPassword` 会把位置 Widget 的目标设为同级的 `WndPassword`。`TOPCENTER,BOTTOMCENTER,0,-40` 使键盘与密码框水平中心对齐，键盘顶边在密码框底边上方 40 像素。密码框移动时键盘保持这两个关系。`AnchorDst=root` 也按同一规则处理，例如 `MessageBox/Wnd_All/Btn_Close` 相对 `MessageBox` 保留右边距 3、上边距 7。

`positioning.nodes` 中的 `widget_cross_node` 表示已经写入动态关系。未唯一导出、存在环、由其它布局控制、几何不一致或缺少足够证据的关系，在 `hd_cross_widget_static` 中附有源字段和原因。真实验收可用 `MacroSettingPanel.ini` 的 `Image_Bg_770x510_Ornament`，改变兄弟背景的尺寸后，装饰图应保持右下对齐。

支持全屏位置挂靠的 DX 将 `AnchorDst=client` 映射到 Widget 的「全屏」位置目标。例如 `LoginPassword/WndLogo` 的 `BOTTOMLEFT,BOTTOMLEFT,30,-20` 对应 Left=30、Bottom=20，窗口移动后仍相对客户区左下角定位。单边挂靠只控制声明的轴。`AnchorDst=root` 继续引用预制根节点。缺少全屏位置能力的旧工程沿用子节点挂根的近似映射，并记录 `client_anchor_as_root`。独立导出的动态模板根位置由实例控制。详见 [DX 全屏挂靠与尺寸跟随](dx-feature-integration.md#311-widget-全屏挂靠与尺寸跟随)。

## Widget 尺寸跟随

支持「尺寸跟随」的 HD 工程会把 `StretchAnchorDst` 写入同一个 Widget 的「尺寸目标」。`StretchAnchorArgs` 的四项依次对应「跟随宽度、宽度增量、跟随高度、高度增量」。例如 `true,-8,false,0` 表示宽度始终为目标宽度减 8，高度保留原值。结果最小为 0。只写尺寸目标时，宽高都跟随，增量均为 0。

位置目标和尺寸目标可以指向不同节点，也可以单独配置尺寸跟随。成功绑定的 Widget 使用 `ALWAYS`，在 Creator 运行时目标尺寸变化后持续刷新。目标工程的引擎或导出器缺少此扩展时，沿用原有的挂靠和双边拉伸转换。

支持全屏尺寸跟随的 DX 将 `StretchAnchorDst=client` 映射到「全屏」尺寸目标。例如 `StretchAnchorArgs=true,-12,false,0` 使宽度随客户区减 12，高度沿用源值。位置仍可指向其它节点。已知缩放或旋转使全屏投影与旧端尺寸计算不等价时，按轴记录 `hd_size_widget_static` 并保留源值。

可在转换报告的 `positioning.nodes[].sizeAnchor` 查看实际绑定。例如 `CoinShop/CoinShop_FaceSave.ini` 中，`Image_BgPopUp_Glassmorphism` 的尺寸目标是兄弟节点 `Image_Bg`，宽高都跟随。目标在 Prefab 外、同轴循环或其它尺寸控制无法等价转换时，`hd_size_widget_static` 会记录原因和源字段。

## 交互滚动条

HD 导出器只展开 ScrollView 的内容子项，并单独导出绑定的轨道。转换器在轨道和方向按钮接线后检查每个 `WndScroll`。如果还有固定子节点，原窗口保留为普通宿主，`cc.ScrollView` 移到与宿主同尺寸、同锚点的 `ScrollView` 子节点。新视口占用原内容的绘制位置，背景、标题和其他按钮留在视口外。已绑定的横竖轨道随内容移入视口，方向按钮跟随轨道。无轨道的列表也执行这项检查。仅含内容和已绑定轨道的普通列表保持原层级。

例如 `LoginCustomRole/WndType_School` 下依次保留 `Handle_TypeS`、`ScrollView` 和 `Btn_LoginQuest`。新视口内是 `WndContainer_School` 与 `ScrollBar_School`。已有 LuaBind 变量仍指向原宿主，滚动方法应调用子视口。转换报告 `visualBindings.<窗口>.scrollViewport` 记录视口名、固定子节点和相对宿主的 Creator 路径。遇到同名节点时用报告中的实际名称。HD 游戏端查找列表项时需考虑 content 层已被展开。

嵌套或带位置偏移的 `ScrollHandle` 使用独立生成的 `ScrollView` 子节点。绑定的 Handle 和轨道移入新视图。Handle 的初始子项世界坐标保持不变，固定 Layout 的四边留白保留原内容区的可用宽高。LuaBind 的隐藏字段 `type` 不影响节点匹配。整个过程只使用已有 Node、ScrollView、Scrollbar、Layout、Widget、Mask 等组件。

报告 `visualBindings.<轨道>.nativeScrollbar.handleViewport` 记录新视图路径、源/目标路径、原内容尺寸和四边留白。没有可用轨道时，嵌套 Handle 的重组信息记录在 `visualBindings.<窗口>.handleViewport`。业务脚本应按这些路径访问内容，并在动态插入条目后更新内容高度。HD 原生端按外视口矩形裁剪，旧 Handle 的独立裁剪边距及渐隐无法等价映射，仍记录限制。`ButtonDisable`、`Disable`、`LockShowAndHide`、`Alpha` 不阻止显式方向绑定，同级按钮仍按目标导出规则移入轨道，并保留禁用、显隐与贴图透明度。工具分别绑定横、竖轴。嵌套 Handle 无法重组时保留内容所在分支的内部层级，报告记录目标引擎对内容位置和裁剪的限制。

HD 的 `WndScroll` 按 `VerScrollBar`、`HorScrollBar` 设置方向。轨道隐藏、透明、尺寸为空、内容或滑块有偏移、布局或变换不同，都保留可解析的引用。隐藏的轨道保留初始显隐，只有隐藏轨道的视口仍能接收滚轮。此时滚轮使用 ScrollView 的原生处理，源步长保留在 `scrollStep`。方向按钮逐个绑定；显式轨道方向与轨道的 `Type` 冲突时取滚动框的声明。多个声明共用一条物理轨道时，绑定到最近的声明宿主；同一宿主的两轴争用时取轨道方向，报告列出冲突引用。

HD 导出要求轨道直属 ScrollView，并提供轨道内的滑块路径。转换器将嵌套轨道移到视口下并换算初始变换。没有可用的滑块 Button 时，可使用显式命名的滑块 Sprite；两者均缺失时，Prefab 保留轨道组件、视口引用和可用方向按钮，停用该轨道组件，HD 仍可导出滚动内容。找不到轨道时只报告该方向的缺失引用。滚动内容优先使用源声明或转换决策，其次识别唯一内容子节点；无法确定内容时，工具保留源节点并用空内容节点满足 HD 导出格式。

2026-12-10 复查了 670 份不同输入的最新历史转换报告，并对出现滚动条未绑定告警的 8 个源界面进行了当前代码的读取与生成检查：

| 界面 | 本次检查结果 |
| --- | --- |
| `LoginServerList.ini` | 修复区服、服务器的嵌套 Handle，以及 EULA 的偏移 Handle；实际一键转换的三处轨道均绑定，保留 LuaBind 与动态 Widget。 |
| `PopupMenuPanel` 四个变体 | 当时的检查因嵌套内容和显隐约束跳过了部分绑定。主界面的当前转换结果见下文。 |
| `LoginRoleList.ini` | 当前源配置可解析唯一滑块，旧报告中的滑块缺失告警未复现。 |
| `CharacterPanel.ini` | 当前 HD 能力支持固定长度滑块，旧报告中的能力不足告警未复现。 |
| `ActivityList.ini` | 5 条轨道可绑定；ModeC 内容视口超出外层边界，GiftModList 轨道或滑块锁定显隐，保留告警。 |

上述其他界面检查使用源配置与当前 PrefabBuilder，不代表业务 Lua 执行或客户端实测，也没有覆盖发布这些界面。登录界面另执行正式转换、Prefab 引用及 LuaBind 类型验证；回归测试包括布局刷新和安装工程的 HD 导出器/FlatBuffers 往返。

`PopupMenuPanel.ini` 的 `WndScroll_Item` 通过生成的 `ScrollView` 绑定 `ScrollBar_Item`。仅带鼠标区域事件（`EventID=512`）的中间 Handle 可以保留原按钮和背景，内容移入视图后，事件冒泡路径随之改变。`Handle_ItemGroup` 的 Layout 随原生滚动内容导出。报告的 `handleViewport.targetPaths` 记录重挂后的 Creator 路径。

`WndScroll_Color` 绑定 `ScrollBar_Item_0`。HD 导出器会展开原生 content，因此转换器将初始隐藏的嵌套 `Handle_Color` 放在独立的 content 节点下，保留原名、尺寸和初始隐藏状态。业务脚本可以单独显示它。两组滑块都保留 `LockShowAndHide=1` 的初始隐藏状态及轨道引用。自动缩放滑块在初始内容未溢出时也能绑定，实际翻页距离与旧 `PageStepCount` 的差异写入报告。

布局报告的裁剪链同时包含源遮罩和滚动内容关系。`WndScroll` 的 `ScrollContainer` 绑定保留给 `cc.ScrollView`，源内容容器启用 `DrawStyle` 遮罩时只在该容器生成矩形 `cc.Mask`，使轨道和方向按钮处于列表遮罩范围之外。

HD 导出器要求轨道是 ScrollView 的直接子节点，滑块及绑定的方向按钮属于这条轨道。源 `AutoResizeSlideButton=0` 可使用固定长度滑块。纵向的上、下按钮和横向的左、右按钮分别绑定到 `decrementButton`、`incrementButton`。名字唯一、同属一个 ScrollView 且能保留定位和显隐的同级按钮会移入轨道。报告 `visualBindings.<轨道>.nativeScrollbar.reparentedArrows` 记录父节点变化，`references` 记录轨道内路径，供重写 Lua 时查阅。

HD 自动调整滑块长度时，随滑块拉伸的背景图在 Creator 中通过 Widget 沿滚动轴跟随。HD 导出器按初始尺寸导出这个 Widget。旧版仅同步显示的滚动条直接移动滑块贴图，按钮的点击矩形保留在原处。这些限制记录在滚动条的转换报告中。

旧 INI 的步数和目标引擎的滚动距离使用不同单位。目标轨道点击固定翻一屏，滑块拖动会连续移动。不同的翻页步长、离散拖动和惯性滚轮会记录在转换报告中。共享或无法安全重挂的方向按钮保留原结构和告警；初始隐藏、禁用和完全透明均不取消方向绑定，INI 显式接线和已核实的 Lua 接线采用同一规则。零尺寸方向按钮保留尺寸，报告标明点击区域为空。当前 Creator 滚动条直接监听方向按钮节点的触摸事件，未检查 `Button.interactable`；转换器保留禁用字段及绑定，并将这一运行时差异记为限制，不自动启用按钮或改写引擎。

单轴竖向固定滑块的旧 `WndContainer` 若与视口同宽、完全在视口内且已有可导出的自上而下固定 Layout，转换器可将上下边距写为 Layout 留白。内容节点对齐视口并保留原节点路径和子项的初始位置，`nativeScrollbar.contentPadding` 记录源边距和内容高度。留白会随内容滚动，DX 按外视口裁剪。左上起排的容器中，所有已知子项都超宽且能在可用高度内排成一列时，Grid 使用 `Start Axis=VERTICAL`，使 Creator 能重排超宽项。动态插入的子项超出可用高度时，目标界面需增大滚动内容高度以保持单列。`SMPopupMenu.ini` 采用 7 和 12 像素留白，旧三段渐隐需按目标界面的裁剪处理。`Btn_Up` 和 `Btn_Down` 都挂在 `ScrollBar_Operate` 下并参与 DX 导出。

### 由 Lua 联动的公告滚动框

`LoginPassword.ini` 的公告页使用同级裁剪 Handle、纵向滚动条和两个方向按钮。转换器核对旧 Lua 中滚轮操作的轨道、轨道驱动的内容位移、按内容高度更新的步数，以及方向按钮操作的对象。关系唯一且 HD 工程支持交互滚动条时，工具在原 Handle 内生成 ScrollView，轨道挂在 ScrollView 下，滑块和方向按钮归入轨道。工具从共同父节点换算各控件位置。内容容器和轨道都是 ScrollView 的直接子节点。只有 `PixelScroll=1`、没有确认 Lua 联动的 Handle 保留原裁剪语义。

视口取原 Handle、轨道、滑块和有面积的方向按钮的最小包围矩形。控件全部在正文内时保持原尺寸。控件越界时按实际方向扩展，以 Widget 四边偏移保留扩展量。零尺寸按钮保留引用和位置，不扩大视口。Creator 的矩形 Mask 挂在 ScrollView 上，外层 Handle 不裁剪轨道。工具不再生成 `MashView` 或缩放补偿。报告中的 `nativeScrollbar.targetPaths` 记录源分节的目标路径，`internalTargetPaths` 记录生成的视口和内容容器路径。

以 `Page_Bulletin` 左上角为原点，公告正文从 `(34, 20)` 开始，尺寸为 208×153。轨道从 `(251, 25)` 开始，尺寸为 15×134。生成的 `Scroll_BulletinContent` 宽度为 208 + 9 + 15 = 232，高度为 153。`BulletinContent` 初始尺寸仍为 208×153，正文、日期和轨道均保持原始尺寸与位置。HD 导出时会展开内容节点，对向左、向上或向下扩展的视口，需在客户端复核正文起点和滚动范围。

登录公告采用人工面板 `Login/PanelLogin.prefab` 中 `Scroll_BulletinContent` 的参数，方向按钮每次移动 20 像素，滚轮每格移动 10 像素。生成的 ScrollView 将 `cancelInnerEvents` 设为 `false`，使 Creator 在拖动超过触摸阈值时继续向滑块发送移动事件。该字段只影响 Creator 的手势分发，HD 原生导出器按滑块和方向按钮的绑定导出轨道。

正文和日期使用固定宽度、换行和自适应高度。目标客户端 `Lua/UI/Login/UILoginView.lua` 的 `SetBulletin` 当前读取视口宽度设置文字换行和内部容器宽度。使用新结构时，业务层需要按正文宽度 208 换行，避免按视口宽度 232 排版后覆盖滚动条。填充文字后仍需更新内部容器高度、安排日期位置并回顶。一键转换报告目录中的 `simplification-review.json` 记录了轨道的匹配证据和实际绑定，`result.json` 记录源滑块名称冲突、空点击区域等限制。
