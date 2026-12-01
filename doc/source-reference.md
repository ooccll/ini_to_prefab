# INI 转 Prefab 的文档与源码入口

分析转换能力、补充属性映射或排查差异时，可直接查阅以下本地资料。源客户端和默认发布工程分属不同目录。

### 属性文档

- 项目内 `doc/uieditor-prop-map.md`：UIEditor 编辑器属性名、中文说明、实际运行时 INI 键、存储方式、默认值、映射状态及源码来源。绝对路径为 `J:\怀旧版策划工具\怀旧版策划库\trunk\ui\AI\AI_Tools\ini_to_prefab\doc\uieditor-prop-map.md`。
- `G:\HD\UIEditor_WPF控件与属性全量说明.md`：控件、属性、枚举选项及源码来源的补充说明。
- 文档中的 `verified` 表示属性映射已核实，不表示本转换器已经支持；编辑器复合属性不能直接当作运行时 INI 键，`unresolved` 项需要继续查源码。
- 两份文档较大，优先按控件名、属性名定向搜索，再读取相关段落。

### 原始编辑器与旧 UI 运行时

根目录：`G:\HD\sword3-products\Source`。

- `Tools\UIEditor_WPF\`：WPF UI 编辑器；解决方案为 `JX3UIEditor_All.sln`。
- `Tools\UIEditor_WPF\Application\JX3UIEditor\resources\IniWnd\`、`IniItem\`、`Data\Animation.ini`：编辑器控件属性、选项及动画属性定义。
- `Tools\UIEditor_WPF\Src\`：编辑器逻辑；`Shared\UIEditorControlShared\Managers\EditorIniData\` 和 `Managers\ClientIniData\` 可用于查属性绑定、初始化和 INI 更新流程。
- `KGUI\driver\buildagent\IniWndBuilder.cpp`、`decoder.cpp`：INI 加载、运行时默认值、字段解码与初始化。
- `KGUI\elem\Components\item\`：`itemhandle.cpp/.h`、`itemtext.cpp/.h` 等 Item 实现。
- `KGUI\elem\Components\wnd\`：`wndcontainer.cpp/.h`、`wndflexcontainer.cpp/.h`、`wndbutton.cpp/.h`、`wndcheckbox.cpp/.h`、`wndnewscrollbar.cpp/.h` 等窗口实现。
- `KGUI\script\`：旧 UI 的脚本接口，例如 `kitemhandleclassscripttable.cpp`；动态布局、节点查找与运行时行为可从此追踪。
- Lua 查找以 `KGUI\script\kwndclassscripttable.cpp` 的 `LuaStation_Lookup`、`LuaWindow_Lookup` 和 `kitemhandleclassscripttable.cpp` 的 `LuaItemHandle_Lookup` 为入口。子窗口查找见 `KGUI\elem\Managers\wndstation.cpp` 的 `SearchChildWindowByPath`。根 Handle 内的查找见 `KGUI\elem\Components\item\item.cpp` 的 `GetItemByTreePath` 和 `itemhandle.cpp` 的 `FindItem`。客户端 `ui\Script\base.lua` 的 `ExecuteWithThisFunction` 负责绑定和恢复回调里的 `this`。
- 分页配对见 `IniWndBuilder.cpp` 的 `BuildPageRelation`，Lua 取当前页和页签的入口是 `kwndclassscripttable.cpp` 的 `LuaPageSet_GetActivePage` 和 `LuaPageSet_GetActiveCheckBox`。节点事件派发见 `KGUI\script\kscriptmgr.cpp` 的 `FireWndEvent`、`FireItemEvent`，Item 事件位见 `KGUI\elem\Managers\itemeventmgr.h`。缓存实例名与索引查找可查 `kitemhandleclassscripttable.cpp` 的 `LuaItemHandle_AppendItemFromData` 和 `LuaItemHandle_Lookup`。

### 目标 Cocos 工程

- 默认工程为 `M:\jx3ue\JX3Client\Tools\CocosCreator\project_hd`，`project.json` 确认版本为 **2.4.9**。
- 默认引擎在 `M:\jx3ue\JX3Client\Tools\CocosCreator\engine`。
- 默认图集、独立图片和字体通过工程目录链接分别指向 `M:\jx3ue\JX3Client\JX3Native\ui` 下的 `UIAtlas`、`Texture` 和 `Fonts`。目标导出器的 `packages\creator-luacpp-support\core\parser\ConvertFireToJson.js` 根据 `Texture` 前缀导出独立图片。
- HD 的新转换产物按格式写入 `JX3Native/ui/Texture` 或 `JX3Native/ui/UIAtlas`，包括 `ui/Image` 下的 `icon`、`Active`、`Adventure`、`ChaptersTga`、`item_pic`。批量转换和 Prefab 发布保留素材相对 `ui/Image` 的目录，自定义 `UIAtlas` 子目录映射到 `Texture` 的同名子目录。图集散图保存在 Creator 工程根目录下的 `UIAtlas`。已有 `Resource` 由游戏沿用，游戏索引按目标工程现有配置扫描。
- 与旧源客户端配套的资源转换脚本仍位于 `G:\HD\sword3-products\tools\CocosCreator\project\Tools\TexUnpacker\TexUnpackerCode`。
- 图集包含 PNG、PLIST、JSON 及对应三份 META。正式转换使用 `--keep-slices`。一键转换按目标工程已有资源复用，生成流程见 [正式图集与单图转换](official-resource-conversion.md)。
- 生成 icon、item_pic UITex 时按帧数选择格式。1 帧通过 `icon_single_image.py` 裁为 PNG 和 PNG META，多帧生成图集。独立资源转换工具支持格式切换并保留第 0 帧可匹配的 UUID。一键转换沿用目标中已有的格式。
- 组件实现：引擎下 `cocos2d\core\components\`，包括 `CCLayout.js`、`CCWidget.js`、`CCButton.js`、`CCToggle.js`、`CCRichText.js`、`CCScrollView.js`、`CCScrollBar.js`、`CCMask.js`。
- 该引擎含项目扩展：`CCLayoutExt.js`、`CCButtonExt.js`、`CCLuaTableView.js`、`CCLuaBind.js`、`CCLuaVariable.js`、`CCLuaVisible.js`、`CCToggleObject.js`、`CCToggleGroupIndex.js` 等。先核实实际实现和序列化字段，再判断能否复用；不能仅凭组件名认定已支持旧 UI 行为。

### 查阅与验证顺序

1. 从 MD 定位控件及实际 INI 字段，再查编辑器定义/保存逻辑。
2. 从 KGUI 加载代码确认默认值、枚举与初始化，再查运行时组件确定布局、显隐、交互等实际行为。行为判断以运行时实现为依据，结合已有用户实测结论；发现冲突时明确记录。
3. 对照目标工程的 Cocos 引擎和扩展组件，区分原生可映射、仅静态还原、近似映射及需要运行时适配的功能。
4. 相邻项目 `..\ini读写SKILL\render\`、`..\prefab读写SKILL\prefab_render\src\` 可辅助理解两端预览计算，但不能代替真实引擎行为验证。
5. 保留 Prefab 序列化初始坐标不代表启用 Layout 后显示位置不变；`ResizeMode=NONE` 仍可能重排子节点。验证应同时检查序列化配置、布局刷新后的状态，以及必要的 Creator 实际表现。
