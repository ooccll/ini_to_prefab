# UI 九宫批量设置工具

双击 [UISliceTool.exe](../slice_tool/UISliceTool.exe)，默认定位到项目的 `JX3Native/ui/UIAtlas`。工具按目录处理全部图片帧，无需 INI 或旧客户端。界面相对路径以 `Tools/IniToPrefab` 为基准，命令行相对路径以当前工作目录为基准。

1. 选择资源目录。默认递归扫描子目录并覆盖已有边距。取消「覆盖已有九宫配置」会保留任一边距非零的整帧，包括原中心区。可直接选择指向资源的目录链接，扫描时跳过下层目录链接。
2. 点击「扫描预览」。按待修改、无需修改、告警分页查看，选中一帧可查看尺寸、边距及中心区变化。预览不写资源。「导出报告」保存完整 JSON 清单。
3. 点击「应用更改」写入预览中的变更。修改选项或目录后需重新预览。文件清单或已读取的元数据发生变化时重新扫描。遇到中断，选择原目录扫描，点击「恢复上次写入」后核对预览。

## 计算与写入

左右各取实际帧宽度的三分之一，上下各取实际帧高度的三分之一，向下取整。使用裁切后的宽高。宽度或高度不足 3 像素时，对应方向的两边均为 0。例：宽 128、高 64 的帧，左右各 42，上下各 21，中心区宽 44、高 22。

图集按帧名匹配 `.plist.meta` 和同名 `.json`，同步四边边距与 `centerRect`。缺少配对文件、帧名或尺寸不一致时跳过整组并告警。独立 PNG 处理 `.png.meta` 中的 SpriteFrame。已符合规则的文件不重写。工具不修改 PNG、UUID、动画组或 Prefab。节点使用 Sliced 模式时才会按九宫边距拉伸。

## 命令行

默认只预览。加 `--apply` 写入，`--keep-existing` 保留非零边距，`--no-recursive` 限定当前目录。原来的 `--ini-dir` 和 `--client-root` 参数已移除。

```powershell
.\slice_tool\UISliceTool.exe --cocos-dir '..\..\JX3Native\ui\UIAtlas' --report 'D:\reports\九宫.json'
.\slice_tool\UISliceTool.exe --cocos-dir 'D:\测试副本\UIAtlas' --apply
```

## 从源码运行与构建

在项目根目录使用带 Tkinter 的 Windows x64 Python 3.12 或更高版本。

```powershell
python -m ini_to_prefab.slice_tool_ui
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --distpath slice_tool --workpath temp/slice-tool-build slice_tool/UISliceTool.spec
```
