# UITex 批量转 Cocos 图集

双击 [UITexAtlasConverter.exe](../atlas_converter/UITexAtlasConverter.exe)，选择 **UITex 源目录** 和 **图集输出目录**，点击 **开始转换**。工具递归扫描源目录并显示每个文件的结果。Windows x64 版 EXE 可以单独复制运行，已包含 Python、UITex 读取工具、排图和 ASTC 编码器。

也可以在 PowerShell 中指定两个目录。

```powershell
.\atlas_converter\UITexAtlasConverter.exe "D:\旧资源\Image" "D:\导出\UIAtlas"
```

例如源文件为 `Image/ChatPanel/EditBox.UITex`，选择 `Image` 后输出目录内会出现 `ChatPanel/EditBox.png`、`.plist`、`.json`、`.ktx` 和四份对应的 `.meta`。将同一组文件一起放入 Cocos Creator 2.4.9 工程的 `assets` 即可导入。可以直接选择工程中的资源目录作为输出。

- 配套 TGA 提供像素，同名 GBK TXT 可提供图素名。选择的源目录决定相对路径和图素名前缀；与客户端图素命名对齐时，请选择 `client/ui/Image`。
- 每份 UITex 导出单页，最大 2048 × 2048。独立版用 MaxRects 排图，PNG 中帧的位置可能与原 INI 工具的 TexturePacker 结果不同。PLIST 和 JSON 记录新位置，JSON 的 `frame` 和 `animates` 保留原帧号和动画。KTX 使用线性 ASTC 6×6。
- 再次输出到同一目录时，按原帧号保留可以匹配的 SpriteFrame UUID 以及已有九宫格设置。单个图集失败会显示文件名和原因，并继续转换其他图集。全部为空帧的图集会跳过，保留此前输出。
- 工具仅生成所选目录下的图集。供游戏使用时，项目自己的全局图素索引仍由游戏发布流程更新。

## 从源码运行或构建

在项目根目录使用 Windows 64 位 Python 3.12+。源码入口使用 Pillow、pypinyin、rectpack 和包内的两个原生程序。

```powershell
python -m pip install pillow pypinyin rectpack
python -m ini_to_prefab.atlas_batch_ui
```

重新生成 EXE 时安装 PyInstaller，再执行以下命令。

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --distpath atlas_converter --workpath temp/atlas-batch-build atlas_converter/UITexAtlasConverter.spec
```
