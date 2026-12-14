# 根据 INI 批量设置 Cocos 图片的三宫和九宫

界面中的相对路径统一以 `JX3Client/Tools/IniToPrefab` 为基准。浏览选择或输入同盘路径后会显示相对路径，跨盘路径保留绝对形式。命令行显式传入的相对路径仍以当前工作目录为基准。

双击 [UISliceTool.exe](../slice_tool/UISliceTool.exe)。Windows x64 单文件版可以复制到其他电脑运行。

1. **INI 目录**选要一起分析的界面目录，扫描包含其子目录。需要按图标 ID 找图片时，工具会尝试从 INI 所在的客户端读取 `ui/Scheme/Case/icon.txt`。对已复制到其他位置的 INI，可以指定**旧客户端根目录**。
2. **Cocos 资源目录**通常选 Creator 工程的 `assets`，或游戏的 `JX3Native/ui`，一次覆盖其中的 `UIAtlas` 和 `Texture`。只处理一个资源分支时，可以单独选择 `UIAtlas`、`Texture` 或对应的子目录。
3. 点**扫描预览**。查看待修改帧、已符合的帧和告警，选中一行可查目标资源、帧号和所有来源 INI 分节。边距依次为左、右、上、下。**导出报告**可保存完整清单。
4. 点**应用更改**，写入本次预览中的变更。发现源 INI 或目标资源在预览后被修改时，重新扫描即可。缺图、帧号不明确等问题会显示在告警中，可独立处理其余能确定的帧。

旧客户端 INI 通常为 GBK。无 BOM 文件优先按 GBK 解码，失败后尝试 UTF-8；外部编辑的 UTF-8 文件建议保存为 UTF-8 BOM。若程序在写入过程中意外退出，用原先选择的 Cocos 目录再次扫描，点击**恢复上次写入**即可核对恢复后的预览。

## 匹配与合并规则

| INI 使用方式 | 九宫 | 横三宫（左中右） | 纵三宫（上中下） |
| --- | --- | --- | --- |
| 图片 `ImageType` | 10 | 11 | 12 |
| 毛玻璃图片 `ImageType` | 17 | 18 | 19 |
| 动画、按钮和复选框 `AnimateType` | 8 | 9 | 10 |

按图片相对 `ui/Image` 的路径匹配，再通过图集 JSON 的原始 `frame` 找到实际 SpriteFrame。动画组和控件状态组通过图集 JSON 中的 `animates` 展开。只有完全没有显式帧号的旧数字命名图集才使用旧名称规则。单帧 `icon` 和 `item_pic` UITex 也可能在 `Texture` 中对应一张独立 PNG。

同一帧跨 INI 汇总所需方向。横三宫设左右，纵三宫设上下，横纵同时出现或有九宫引用时设四边。已发布的非零方向也会参与合并。每个方向按该帧原始尺寸的三分之一取整，极小尺寸沿用原转换器的像素限制。原来手工设置的边距如需重算，会在预览中显示前后数值。例如 194 × 29 的图，横三宫为 `64 / 64 / 0 / 0`，补齐纵向后为 `64 / 64 / 9 / 9`。

如果某个要求切片的方向只有 1 像素，或裁剪后的帧容不下所需边距，工具会跳过该帧并列出原因。两边边距之和恰好占满这一方向时，预览会提示中心区宽度或高度为零。

独立图片更新 `.png.meta` 的 SpriteFrame，图集更新 `.plist.meta` 和游戏图集 `.json` 中该帧的 `centerRect`。PNG、UUID 和动画组保持原状。展示效果沿用节点自身的 `cc.Sprite` 绘制模式，使用切片拉伸的节点应设为 `Sliced`。

## 命令行

默认预览。加 `--apply` 才写入资源。`--report` 指定 UTF-8 JSON 报告，可以重复写入本工具生成的报告。

```powershell
.\slice_tool\UISliceTool.exe --ini-dir 'D:\client\ui\Config\Default' --cocos-dir 'D:\project\assets' --report 'D:\reports\宫格.json'
.\slice_tool\UISliceTool.exe --ini-dir 'D:\界面副本' --client-root 'D:\client' --cocos-dir 'D:\project\assets' --apply
```

## 从源码运行与构建

在项目根目录使用 Windows x64 Python 3.12 或更高版本，Python 需要包含 Tkinter。INI 读取使用仓库内置的 `ini_tool.exe`。

```powershell
python -m ini_to_prefab.slice_tool_ui
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --distpath slice_tool --workpath temp/slice-tool-build slice_tool/UISliceTool.spec
```
