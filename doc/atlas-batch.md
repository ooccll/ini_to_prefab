# 批量转换 UITex 图集和独立图片

界面中的相对路径统一以 `JX3Client/Tools/IniToPrefab` 为基准。浏览选择或输入同盘路径后会显示相对路径，跨盘路径保留绝对形式。命令行显式传入的相对路径仍以当前工作目录为基准。

双击 [UITexAtlasConverter.exe](../atlas_converter/UITexAtlasConverter.exe)，选择 **素材源目录**，确认窗口显示的图集、图集散图和独立图片输出位置，再点击 **开始转换**。工具递归扫描子目录，按资源逐项显示结果。Windows x64 版 EXE 可以单独复制运行。

默认将图集写入 `../../JX3Native/ui/UIAtlas`，图集散图写入 `../CocosCreator/project_hd/UIAtlas`，独立图片写入 `JX3Native/ui/Texture`。HD 工程通过 `project_hd/assets/UIAtlas` 和 `project_hd/assets/Texture` 导入打包图集和独立图片。若源目录在客户端的 `ui/Image` 下，工具按 `ui/Image` 保留源层级和图素名前缀。例如只选择 `ui/Image/Login`，输出仍包含 `Login/`。其他素材以及旧工程和普通导出目录按所选源目录保留层级。

使用 `UIAtlas` 布局时，`icon` 和 `item_pic` 的单帧 UITex 按原帧矩形裁出 PNG，和 PNG META 一起写入 `Texture`。这两个目录的多帧 UITex 和其他目录的 UITex 都输出到 `UIAtlas`，散图写入 Creator 工程根目录的 `UIAtlas`。单独选择 `icon`、`item_pic`、`Active`、`Adventure`、`ChaptersTga` 或其中的子目录时，仍保留源目录层级和图素名前缀。

重新转换 `icon` 或 `item_pic` 时，可在 `Texture` 下的单图和 `UIAtlas` 下的图集之间切换。转换保留可匹配的纹理 UUID、第 0 帧 SpriteFrame UUID 及其九宫格设置，并在同一发布事务中清理另一目录的同名旧资源文件。失败或中断可以恢复原文件。如果两个目录已有同名产物，工具报告冲突。单帧为空帧时跳过并保留已有产物，帧表损坏或裁切越界时报错。

一键转 Prefab 会沿用 `Texture` 或 `UIAtlas` 中已安装的格式。历史 `Resource` 文件由游戏继续使用。若手工迁移旧图集，需检查游戏索引中的同名图素，同时迁移图集和 META。迁移旧图标时还需检查游戏 Lua 中对 `Resource/icon` 的直接读取。

以 `client/ui/Image` 为素材源目录时，默认输出如下。

| 源文件 | 输出位置和内容 |
| --- | --- |
| `ChatPanel/EditBox.UITex` 和配套 TGA | 打包图集写入 `JX3Native/ui/UIAtlas/ChatPanel/EditBox.*`，包括 PNG、PLIST、JSON 和三份配套 META。每个有效帧写入 `project_hd/UIAtlas/ChatPanel/EditBox/`，PNG 文件名与 PLIST 中的帧名一致。 |
| `Login/Logo.tga` | `Texture/Login/Logo.png` 和 `Texture/Login/Logo.png.meta`。有同名 CFG 时读取 `[PreSize]` 尺寸。 |
| 独立 PNG、JPG、JPEG、BMP | 同一 `Texture` 目录规则，输出 PNG 和 PNG META。 |

**图集输出目录** 可以自定义，窗口会同步显示散图和独立图片的目标目录。

- 选择 HD 的 `JX3Native/ui/UIAtlas/Event` 或 `project_hd/assets/UIAtlas/Event` 时，散图写入 `project_hd/UIAtlas/Event`，独立图片写入对应的 `Texture/Event`。
- 选择 Creator 工程的 `assets/UIAtlas2` 时，散图写入该工程根目录下的 `UIAtlas2`。
- 选择普通导出目录，如 `D:/导出/结果` 时，图集写在该目录内，散图写入 `Slices` 子目录，独立图片写入 `Texture` 子目录。自建的 `D:/导出/UIAtlas/Event` 仍将独立图片写入同级布局的 `D:/导出/Texture/Event`；直接选择旧客户端的 `UIAtlas2/dx` 时，独立图片沿用选定目录。

命令行支持仅指定源目录使用 HD 默认位置，也支持显式指定图集输出目录。

```powershell
.\atlas_converter\UITexAtlasConverter.exe "D:\旧资源\Image"
.\atlas_converter\UITexAtlasConverter.exe "D:\旧资源\Image" "D:\导出\结果"
```

## 转换细节

- icon 和 item_pic 目录中的单帧 UITex 输出独立 PNG；这两个目录的多帧 UITex 及其他目录的 UITex 按图集输出。工具识别同名 TGA 以及 UITex 文件头实际指定的底图，避免把配套图片重复输出到 `Texture`。图集可使用同名 GBK TXT 提供图素名。
- 每份 UITex 导出单页，最大 2048 × 2048。独立版用 MaxRects 排图，PNG 中帧的位置可能与原 INI 工具的 TexturePacker 结果不同。PLIST 和 JSON 记录新位置，JSON 的 `frame` 和 `animates` 保留原帧号和动画。不生成 `.ktx`、`.ktx.meta`，也不再调用或打包 ASTC 编码器。
- 散图从配套 TGA 裁出，保留每帧的尺寸和 RGBA 像素，跳过空帧。散图和打包文件一起发布，单个图集发布失败会回滚。重复转换会更新当前帧名对应的 PNG，保留目录中的其他文件。
- 已有散图仅大小写不同时，覆盖后使用本次生成的文件名。若同一图集的两个有效帧仅大小写不同，或有效帧的图素名含 Windows 非法字符，该图集会按原名报错并保留原有产物。完全同名的帧沿用追加帧号的规则。
- 再次输出到同一目录时，按原帧号保留可以匹配的 SpriteFrame UUID 以及已有九宫格设置。单个图集失败会显示文件名和原因，并继续转换其他图集。全部为空帧的图集会跳过，保留此前输出。
- 同一源目录中的独立图片如果会写到同一个 PNG（例如 `cursor/normal.tga` 和 `cursor/normal.png`），日志会列出冲突文件，保留该位置原有资源并继续转换其余文件。
- 供游戏使用时，全局图素索引由游戏发布流程更新。

## 从源码运行或构建

在项目根目录使用 Windows 64 位 Python 3.12+。源码入口使用 Pillow、pypinyin、rectpack 和包内的 MergeTgaCli 原生程序。

```powershell
python -m pip install pillow pypinyin rectpack
python -m ini_to_prefab.atlas_batch_ui
```

重新生成 EXE 时安装 PyInstaller，再执行以下命令。

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --distpath atlas_converter --workpath temp/atlas-batch-build atlas_converter/UITexAtlasConverter.spec
```
