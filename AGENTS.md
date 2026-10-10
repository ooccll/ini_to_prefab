# 项目规则

- 每次对项目文件做出修改后，必须使用 Git 提交。
- Git 提交信息必须使用中文，并简要说明本次修改内容。
- 如果已关联的远端仓库，每次 Git 提交完成后，必须自动推送到已关联的远端仓库。
- 如果本地正在运行的工具窗口锁住默认构建输出目录，必须强行关闭该工具进程后，再使用默认输出目录进行构建、测试或启动验证。
- INI 转 Prefab 只能映射到目标工程已有的组件、属性和资源能力。用户明确要求不新增组件：禁止生成、引入或发布自定义适配脚本组件及额外运行时库（如 Legacy*、Yoga）。无法等价表达的功能保留静态结果和源事实，并记录告警；不得通过新增组件补齐。

## INI 转 Prefab 的文档与源码入口

以下本地资料已于 2026-10-10 确认存在。分析转换能力、补充属性映射或排查差异时，可直接只读查阅，不必再次向用户索要源码位置。路径失效时再搜索；这些是参考工程，修改转换工具不代表需要修改它们。

### 属性文档

- 项目内 `uieditor-prop-map.md`：UIEditor 编辑器属性名、中文说明、实际运行时 INI 键、存储方式、默认值、映射状态及源码来源。绝对路径为 `J:\怀旧版策划工具\怀旧版策划库\trunk\ui\AI\AI_Tools\ini_to_prefab\uieditor-prop-map.md`。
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

### 目标 Cocos 工程

- 工程：`G:\HD\sword3-products\tools\CocosCreator\project`；`project.json` 确认版本为 **2.4.9**。
- 引擎：`G:\HD\sword3-products\tools\CocosCreator\engine`。
- 组件实现：引擎下 `cocos2d\core\components\`，包括 `CCLayout.js`、`CCWidget.js`、`CCButton.js`、`CCToggle.js`、`CCRichText.js`、`CCScrollView.js`、`CCScrollBar.js`、`CCMask.js`。
- 该引擎含项目扩展：`CCLayoutExt.js`、`CCButtonExt.js`、`CCLuaTableView.js`、`CCLuaBind.js`、`CCLuaVariable.js`、`CCLuaVisible.js`、`CCToggleObject.js`、`CCToggleGroupIndex.js` 等。先核实实际实现和序列化字段，再判断能否复用；不能仅凭组件名认定已支持旧 UI 行为。

### 查阅与验证顺序

1. 从 MD 定位控件及实际 INI 字段，再查编辑器定义/保存逻辑。
2. 从 KGUI 加载代码确认默认值、枚举与初始化，再查运行时组件确定布局、显隐、交互等实际行为。行为判断以运行时实现为依据，结合已有用户实测结论；发现冲突时明确记录。
3. 对照目标工程的 Cocos 引擎和扩展组件，区分原生可映射、仅静态还原、近似映射及需要运行时适配的功能。
4. 相邻项目 `..\ini读写SKILL\render\`、`..\prefab读写SKILL\prefab_render\src\` 可辅助理解两端预览计算，但不能代替真实引擎行为验证。
5. 保留 Prefab 序列化初始坐标不代表启用 Layout 后显示位置不变；`ResizeMode=NONE` 仍可能重排子节点。验证应同时检查序列化配置、布局刷新后的状态，以及必要的 Creator 实际表现。
