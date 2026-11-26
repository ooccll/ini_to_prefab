# 批量转换 UITex 图集和独立图片

双击 [UITexAtlasConverter.exe](../atlas_converter/UITexAtlasConverter.exe)，选择 **素材源目录**，确认窗口显示的图集、图集散图和独立图片输出位置，再点击 **开始转换**。工具递归扫描子目录，按资源逐项显示结果。Windows x64 版 EXE 可以单独复制运行。

默认将图集写入 `M:/jx3ue/JX3Client/JX3Native/ui/UIAtlas`，图集散图写入 `M:/jx3ue/JX3Client/Tools/CocosCreator/project_hd/UIAtlas`，独立图片写入 `JX3Native/ui/Texture`。HD 工程通过 `project_hd/assets/UIAtlas` 和 `project_hd/assets/Texture` 导入打包图集和独立图片。若源目录在客户端的 `ui/Image` 下，工具按 `ui/Image` 保留源层级和图素名前缀。例如只选择 `ui/Image/Login`，输出仍包含 `Login/`。其他素材以及旧工程和普通导出目录按所选源目录保留层级。

使用 `UIAtlas` 布局时，源目录中 `icon/` 下的资源统一写入同级 `Resource/icon/`，默认位置为 `M:/jx3ue/JX3Client/JX3Native/ui/Resource/icon`。单独选择 `icon` 或其子目录也保留 `icon/` 层级。icon UITex 只有 1 帧时按原帧矩形无损裁出 PNG，仅输出 PNG 和 PNG META，不生成 PLIST、JSON 或图集散图；多帧 UITex 继续输出图集及散图，散图仍位于 `project_hd/UIAtlas/icon/`。`item_pic` 也按相同帧数规则处理，其他目录中的单帧 UITex 继续按图集处理。

重新转换已有 icon 时，单帧图集转单图会保留可匹配的纹理 UUID、第 0 帧 SpriteFrame UUID 和九宫格设置，并在同一发布事务中清理同名旧 PLIST、JSON、KTX 及其 META；失败或中断可以恢复原文件。单图变为多帧图集时同样保留第 0 帧身份。单帧为空帧时跳过并保留已有产物；帧表损坏或裁切越界时报错并保留已有产物。此规则也适用于旧 `UIAtlas2` 和普通输出目录中的 icon 素材。

`Active/`、`Adventure/`、`ChaptersTga/` 与 `icon/` 使用相同的隔离规则。原始素材位于 `ui/Image` 下；此前输出在 `ui/Texture` 下的这三个目录，今后统一输出到以下位置，并保留各目录内部层级。单独选择这些源目录或其子目录转换时也保持相同路径及图素名前缀。窗口的“隔离资源输出目录”显示 `Resource` 根目录。

| 此前的输出目录 | 现在的输出目录 |
| --- | --- |
| `ui/Texture/Active` | `ui/Resource/Active` |
| `ui/Texture/Adventure` | `ui/Resource/Adventure` |
| `ui/Texture/ChaptersTga` | `ui/Resource/ChaptersTga` |
| `ui/UIAtlas/item_pic` | `ui/Resource/item_pic` |

`item_pic/` 同样使用上述隔离和帧数规则：源素材 `ui/Image/item_pic` 中的资源统一输出到 `ui/Resource/item_pic`；1 帧 UITex 输出 PNG 和 PNG META，多帧 UITex 继续输出图集。保留目录层级及可匹配的 UUID；多帧图集保留原图素名前缀。已迁移的目录 META 一并保留；多帧图集的散图仍位于工程根目录的 `UIAtlas/item_pic` 下，单帧 UITex 不生成散图。

Prefab 转换的资源路径同步按上述隔离规则定位。`Resource` 是有意隔离的游戏资源目录，不创建 `project_hd/assets/Resource` 链接，也不将整个目录导入 Creator；转换输出到该目录不代表 Creator 已导入这些资源。游戏图素索引配置仍需扫描 `Resource`。独立图片会输出 PNG 和 META；当前目标导出器仅将 `Texture` 前缀识别为独立图片，放在 `Resource` 的独立图片用于游戏导出前需确认目标导出器支持，UITex 图集不受此限制。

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
