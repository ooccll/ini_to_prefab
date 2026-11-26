# 正式图集与单图转换

一键转 Prefab 优先绑定目标工程已有的图集和单图。文件齐全且资源关联有效即可复用，已有帧、UUID、宫格边距和文件内容均以目标工程为准。只有目标资源缺失时才转换。分阶段准备和独立资源转换的入口见 [工具使用说明](README.md) 和 [批量资源转换](atlas-batch.md)。

生成 icon、item_pic 资源时按 UITex 帧数分流。1 帧按原帧矩形裁出独立 PNG 并补齐 PNG META，多帧走正式图集流程。资源分别位于 `Resource/icon` 和 `Resource/item_pic`，保持与 Creator assets 隔离。一键转 Prefab 时以目标中已安装的格式为准。独立资源转换工具支持格式切换并保留能匹配的第 0 帧身份。

本工具调用源客户端对应 Cocos 工程下 `Tools/TexUnpacker/TexUnpackerCode/` 中的正式 Python 工具拆帧和打包，并通过 `MergeTgaCli` 读取源帧、动画和校验源数据。

## 输入和产物

| 输入 | 转换方式 | 发布资源 |
| --- | --- | --- |
| UITex＋TGA | `UITexToAtlas.py --keep-slices` | PNG、PLIST、JSON 及三份 `.meta` |
| 独立 TGA＋可选同名 CFG | `TGAToPNG.py --overwrite` | PNG、PNG `.meta` |
| PNG | 复制原图 | PNG、PNG `.meta` |
| JPG/JPEG/BMP | Pillow 转 RGBA PNG | PNG、PNG `.meta` |

两个正式工具使用当前 Python 解释器，`--src-root` 固定为源客户端的 `ui/Image`，`--dst-root` 指向任务独立暂存目录。正式图集默认写入 `M:/jx3ue/JX3Client/JX3Native/ui/UIAtlas`，独立图片默认写入 `M:/jx3ue/JX3Client/JX3Native/ui/Texture`。Creator 通过 `assets/UIAtlas` 和 `assets/Texture` 访问两处资源。两类输出均保持源文件相对 `ui/Image` 的路径。例如 `ui/Image/Login/Logo.tga` 生成 `Texture/Login/Logo.png` 和 `Texture/Login/Logo.png.meta`，`ui/Image/Panel/Button.UITex` 生成 `UIAtlas/Panel/Button` 的图集资源及元数据。

HD 独立结果包和分阶段的 `prepare-visual` 默认也分别使用 `assets/UIAtlas` 与 `assets/Texture`。选择 `UIAtlas/<子目录>` 时两类资产各保留该子目录。已生成的 `visual-assets.json` 按其中的 `images[].target` 定位暂存资源，旧 `UIAtlas2` 工程保留原来的单图目录。

Windows 调用期间将暂存输出目录映射为临时盘符，把短路径传给 `--dst-root`，防止大量帧的完整路径参数触发 TexturePacker 启动时的 WinError 206。即使原目录只有英文也使用短路径。转换及子进程结束后释放盘符，产物仍位于原任务目录，源根、正式帧名和最终发布路径不变。

TGAToPNG 读取同名 CFG 的 `[PreSize] Width/Height`，通过 LANCZOS 缩放还原尺寸。本工具直接采用 PNG 像素和最终尺寸，不重复缩放或裁切。没有 CFG 时使用 TGA 实际尺寸；字段缺失、解析失败等回退行为由正式工具决定，工具输出的警告会记录到 `visual-assets.json` 和转换报告。非法尺寸导致转换失败时停止发布。

有同名 UITex 的 TGA 会被正式工具跳过；本工具检查实际产物，未生成独立 PNG 时明确报错，不能把退出码 0 当作转换成功。正式工具缺失、超时、异常或图集产物不完整时不回退旧实现。单次转换超时 600 秒；Windows 超时会结束本次启动的转换进程树。

生成图片需要 Pillow。生成图集还需要 click、psutil、pypinyin 和正式工具目录下的 TexturePacker。

## 帧、动画和九宫格

字体沿用目标 `assets/Fonts` 根目录下已有字体的 UUID。没有内容匹配且元数据有效的字体时，回退到根目录下的 `fzht_GBK.TTF`。需要回退时，缺失字体或有效元数据会报错。转出的 Prefab 保留源字号和文字样式，选定字体仅复制到校验包用于校验。[字体与一键转换](README.md)

新图集使用正式工具输出的名称。有同名 GBK TXT 帧表时，正式工具按原图素文件名生成拼音名称，例如 `ChatPanel_EditBox_(new)beijingtiao.png`；同名冲突时由正式工具追加帧号消歧，本工具不参与命名。无 TXT 或该帧没有有效文件名时，回退为 `ChatPanel_EditBox_14.png`。帧号不压缩空帧编号。打包产物遗漏源图集中的有效帧、几何非法或 PNG/PLIST/JSON 不完整会阻断发布。全空图集不发布，空帧仍产生空 SpriteFrame 引用。

按照 2026-11-05 的正式源码，TXT 缺行、File 为空或读取失败时使用帧号命名。正式 MD 写的“File 为空会跳过”与这段源码有差异，转换器按源码处理。零尺寸帧保持空引用。INI 引用的源图片或 UITex 像素贴图不存在、所选帧号越界时，对应的 SpriteFrame 留空，转换继续。日志和结果报告按引用记录节点、图片及缺失原因。

帧号通过正式 JSON 条目的整数 `frame` 字段定位，PLIST/META 名称仅作为资源键。例如名称 `anniu_99.png` 的 `frame` 为 1 时，它就是第 1 帧。图素名和帧号必须各自唯一，JSON、PLIST、META 帧集合必须对应；混合缺失、非法或重复 frame 均报错。新生成图集要求完整 frame 字段；仅读取完全没有 frame 字段的旧数字命名资源时，允许按旧规则解析。散图缓存也按正式名称集合校验。

正式 JSON 的普通帧字段及末尾 `animates` 保留；动画组的组号、帧顺序、间隔用于 Prefab 原生动画。本工具不添加后缀、不重命名、不生成九宫格资源别名，PLIST、JSON 和 META 使用正式工具的帧名。全局索引由原 `SpriteNameToFile.exe` 按原配置扫描，校验只检查正式图素，不把各图集共用的 `animates` 元数据名当作图素。

宫格边距按每帧原尺寸三等分并向下取整；横向三宫只设左右，纵向三宫只设上下，九宫设四边。边距写入图集 `.plist.meta` 或单图 `.png.meta` 的 SpriteFrame，同时更新图集 JSON 的 `centerRect`。Prefab、按钮状态和 AnimationClip 都通过 UUID 引用正式资源，不再内嵌 SpriteFrame，也不生成资源变体。图片仍为 `cc.Sprite`，宫格模式使用 Sliced；普通模式保持 Simple。

新生成的图集中，同一帧的不同宫格要求按轴合并。复用时沿用现有帧的宫格边距，遇到缺少所需边距的帧会记录 `target_slice_borders_missing`。单图覆盖整张纹理，`cc.Sprite._atlas` 为 null。

完全没有显式 `frame` 字段的旧图集按旧数字名称匹配原帧，跳过旧工具生成的 `__slice10`、`__slice11` 等切片别名。含显式 `frame` 字段的正式名称按原名保留。

单图 `.meta` 的纹理类型为 `sprite`，完整矩形使用 `trimType=custom`，避免导入器按透明边裁切。本工具负责 `.meta`、UUID、引用验证及身份记录；正式转换工具不生成 `.meta`。引用检查覆盖 Prefab 和 AnimationClip 中的内嵌 SpriteFrame 纹理；Prefab 引用修复支持 `content.texture` UUID 字符串。

新旧图集按原帧号保留 UUID，发布时采用新版正式名称。`resource-identities.json` 的图集子帧记录附带 `frame`；引用修复先查原 META 键，名称变化时再使用帧号和当前 JSON 定位。旧报告只在原键可明确识别为旧数字帧名时回退；不确定的拼音名不会通过尾部数字猜测新资源。

旧静态预览程序不能直接读取内嵌 SpriteFrame。渲染差异图时，将必要资源复制到一次性预览目录，把内嵌帧映射为临时 subMeta 供预览程序读取；正式 PNG、META、Prefab 均不因此改写。预览完成后临时目录删除，报告标记 `nativeSpriteFramePreview`。

## 中间散图与事务

正式 UITex 工具保留的帧 PNG 位于：

```text
<任务暂存目录>/official_<ID>/<相对目录>/<名称>_slices/<名称>/<正式图素名>.png
```

例如 `ChatPanel/EditBox_slices/EditBox/ChatPanel_EditBox_14.png`。正式发布的源切图使用正式帧名，按图集相对 `assets` 的路径保存到 Creator 工程下。默认保存位置是 `project_hd/UIAtlas/<图集相对路径>/`。独立结果包在包内保存源切图。任务成功后清理暂存目录，失败时保留诊断和正式工具日志。

一键转换复用已有图集或单图时，仅把绑定所需的文件复制到暂存区。打包缓存、源散图和索引工具无需参与复用判断。生成新图集时发布新增的源散图，并用原索引工具生成全局索引。

目录 META、资源、源切图、身份库、索引和 Prefab 的写入参与发布事务。输入及目标并发变化阻断发布，索引或最终验证失败时回滚文件内容和原时间戳。

## 验证

```powershell
python -m pytest tests -q
python tests/verify_official_resources.py
python tests/verify_event_slices.py
```

`verify_official_resources.py` 使用本机正式工具和 Creator 2.4.9，在 `temp/official-resources/<ID>/` 内验证：

- 正式单图输出与直接调用 TGAToPNG 的字节一致，包含实际 EYSLogo TGA/CFG；实际 RevivePanel UITex 转换和引用有效。
- 单图 META 与 Creator 自动生成的 META 在 UUID、名称及设定边距归一后内容一致；全部候选 META 冷导入及重启后字节不变。
- 从真实 Prefab 加载普通单图、共享九宫资源、按钮、图集九宫和动画，执行 WebGL 渲染及像素比较，并验证交互 Handle、文字的原生按下和单击事件。
- 正式源资源和工具脚本哈希保持不变。

`verify_event_slices.py` 读取已发布的 NewPet，在 `temp/newpet-creator/<ID>/` 创建独立 Creator 工程，导入副本并调用目标项目的真实导出器。检查两个 Handle、悬停图片、交互文字均导出为 Button，文字子节点导出为 Label，Image_ClassNormal 导出为引用原图素的 Sliced Sprite，资源边距为 `[64,64,0,0]`；同时渲染该三宫资源。原工程和源文件不被验证脚本修改。

2026-11-04 验证记录：`temp/official-resources/cc98b50c1328/verification.json`；15 份 META 稳定，4 项 WebGL 比较最大通道差均为 0。该临时证据不随 Git 分发，可用上面的命令重建。

同日补充 WinError 206 回归：300 帧、长英文工作目录转换通过；完整测试 407 项通过。实际 `NewPet.ini` 在隔离目录完成 32 组资源准备、Prefab 生成、引用检查和静态渲染校验，报告位于 `temp/newpet-short-path-430bfc6608/package/result.json`。此前失败的 CommonPanel、newPetsName、newPetsName2 图集均已通过；验证未发布到正式资源目录。

保留正式名称后的验证：`temp/official-resources/7476f6a276ed/verification.json`。15 份 META 冷导入和重启后稳定，普通单图、单图九宫格、按钮、图集九宫格、原生动画共 5 项 WebGL 比较最大通道差均为 0，候选 Prefab、PLIST、JSON 和 META 不含工具切片别名。

实际 NewPet 整套复测：`temp/newpet-official-names-604cabec03/package/result.json`；32 组资源转换成功，全部候选资源及 Prefab/AnimationClip 均无旧切片别名。静态预览处理 18 处内嵌帧，缺失 SpriteFrame 为 0；本次仍只生成隔离结果包。

2026-11-05 TXT 命名同步验证：完整回归 429 项通过。`temp/official-resources/beaea9f9563c/verification.json` 包含真实 Button_Paper UITex/TGA/TXT 和带拼音、数字尾缀的测试帧；19 份 META 经 Creator 冷导入和重启后稳定，5 项 WebGL 比较最大通道差均为 0。NewPet 完整转换报告为 `temp/newpet-txt-map-765d375fbb/package/result.json`，32 组资源成功，Button_Paper 的 133 帧按正式 JSON 映射解析。以上仅生成隔离结果包。

2026-11-05 事件按钮及共享宫格修正：完整回归 491 项通过。`temp/official-resources/562bc638eed1/verification.json` 记录 19 份 META 冷导入、重启稳定及 5 项 WebGL 像素比较（最大差为 0）；同次验证执行了交互 Handle、文字的原生按下/单击检查。`temp/newpet-creator/7ff8a1ba7dcd/verification.json` 记录 NewPet 副本的真实 Creator 导入、目标导出器结果及 Image_ClassNormal 的 200×29 三宫渲染。图片、Prefab 元数据保持稳定，已有字体 META 在副本中仅发生排版规范化。

此次已正式重新生成 NewPet，重复转换报告为 `reports/publish_20261105_151503_176g0ci7/result.json`：32 组图集全部复用、无重新打包，800 处资源引用可解析，源 INI、Prefab UUID 和关键图素 UUID 保持不变。报告仍保留未迁移 Lua 业务及其他非等价行为的复核标记，不代表完整游戏逻辑已经迁移。

2026-11-05 字体回退验证：完整回归 549 项通过，NewPet 发布报告为 `reports/publish_20261105_182215__6y5jwpk/result.json`。缺少匹配 Cocos 资源的 `fzxk.ttf` 回退到 Base 方正黑体，41 个 Label 均使用有效字体资源；32 组图集全部复用、806 处引用可解析，正式 Fonts 目录 35 个文件的内容及 META 哈希均不变。`temp/newpet-creator/f13bfaf30219/verification.json` 记录真实 Creator 导入和目标导出器验证，包含独立的缺失字体样例：中文文本使用方正黑体 UUID、24px 字号及原描边/阴影，Creator 生成有效文字渲染数据。校验样例及所需字体副本仅在临时目录中，未向正式工程导入字体。
