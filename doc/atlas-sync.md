# 图集生成同步说明

> 2026-11-26 更新：当前转换仅输出 PNG、PLIST、JSON 及三份 META，已移除 KTX 生成、发布和缓存依赖。下文中的 ASTC/KTX 说明仅属于历史验证记录。

> 本文记录 2026-11-03 的旧打包流程与验证。2026-11-04 起 UITex、单图已切换正式转换工具；当前命名、CFG、产物、散图恢复及缓存规则以 [正式图集与单图转换](official-resource-conversion.md) 为准。下文不再作为当前打包参数约定。

本项目于 2026-11-03 对齐相邻 `AI_FIGMA_PREFAB/tools/prefab_preview_c++` 的普通 `atlas.pack`。基准是 `gui_imgui/atlas_jobs.cpp` 的实际实现；参考 README 中的“未知字段保留”等旧描述不作为规则依据。

## UITex 空帧

宽或高为 0 的帧为空帧。拆帧时跳过这些槽位，其余帧保留 CLI 原始索引，不压缩编号、不生成占位图。资源清单每个图集的 `emptyFrames` 记录空帧索引；全空图集标记 `packingStatus: empty`，不打包、不发布图集文件。

INI 引用空帧时保留控件及布局，`cc.Sprite` 的 `_spriteFrame` 和 `_atlas` 均为空；九宫格不生成该帧的切片。报告以非阻断的 `atlas_empty_frame` 告警记录控件名、图集路径和帧索引。按钮状态序列保留原索引，原生动画用空值关键帧保留该帧的持续时间，不跳到下一张有效图片。

缓存记录空帧索引，每次准备均核对源帧信息。提取规则指纹升级后旧缓存首次重建；源更新明确变为空帧时允许移除对应的旧帧及切片，其他共享帧的保护规则不变。全空图集不覆盖既有共享图集文件，但本次 Prefab 不再引用它们。

负尺寸、损坏的帧表、越界引用、源文件缺失及有效帧导出失败仍属于资源异常，不能当作空帧忽略。一键转换在资源准备阶段停止并报告具体异常；源 INI、UITex 和 TGA 均不修改。

## 差异与处理

| 项目 | 同步前 | 当前规则 |
|---|---|---|
| 输入 | UITex 导出 TGA；单图另走一套参数 | UITex 按 CLI 原索引提取为无损 PNG，直接图片也转为 PNG；统一入口 |
| 尺寸与裁切 | 主要依赖 TexturePacker 默认值 | 最大 2048、NPOT、禁旋转、trim=None、force-publish |
| 间距 | 未显式统一 | shape-padding=2、border-padding=2、padding=0、inner-padding=0，参数顺序与参考一致 |
| 通道和扩边 | 默认值 | 所有 alpha=255 时 RGB888，否则 RGBA8888；单图或同尺寸 POT 组 extrude=0，其余为 1 |
| 新帧名 | `legacy_<hash>_<index>` | 成品相对 MUI 路径以 `_` 连接作为前缀，加 `frame_0000.png`；不重复添加前缀 |
| JSON META | `1.0.0/asset` | `1.0.2/json`；KTX 保持 `1.0.3/asset` |
| 导入设置 | PNG 保留未知字段，帧部分设置被重置 | 按 Creator 支持字段保留、去掉未知字段；支持九宫格、裁剪设置、spriteType 和平台设置迁移 |
| UUID | 路径派生 v5 | 首次导入 v4；已有有效身份保留，暂存目录不参与身份派生 |
| 缺失/坏 META | 失败退出 | 备份原文，优先有效 META，再查本工具身份库和 Creator `library/uuid-to-mtime.json`，否则重导入；不从 rawTextureUuid 反推身份 |
| META 字节 | 通用报告写法、末尾换行 | Creator 字段顺序、UTF-8 无 BOM、LF、两空格、无末尾换行，整数不带 `.0` |
| PLIST 字节 | plistlib 默认排版 | 与参考普通打包的 XML 输出顺序和格式一致；纹理文件名指向最终 PNG |
| 游戏 JSON | 两空格、直接字典顺序 | 从最终合并 META 导出；默认 Tab、无末尾换行，兼容已有四空格缩进、JS 数字键顺序/数值格式及旧导出语义 |
| 几何 | 主要检查纹理关联 | 检查 PNG/PLIST 尺寸、帧正尺寸、原尺寸、位置及旋转后边界；非法/非整数 PLIST 坐标报错 |
| 源切图与目录 | 临时切图，无目录 META | 保存源切图；补齐图集子目录 `1.1.3/folder` META，保留目录身份 |
| 全局索引 | 不生成 | 原程序按原配置完整扫描，120 秒超时；验证本次所有帧及路径后发布 |
| 并发与恢复 | 工具自身发布锁 | 保留原锁，增加与参考相同命名的 Windows 图集互斥锁；所有产物、身份记录和缓存进入发布及中断恢复日志 |

ASTC 继续采用线性 6×6、exhaustive。编码器选择同时检查 AVX2、F16C、FMA3 和操作系统支持，缺少对应可执行文件时退回 SSE2。

## 保留的兼容边界

- 已有图集保留旧帧名和可匹配的 UUID，不批量改名；仅新图集按参考前缀命名。
- INI 宫格边距直接写入正式帧 META 与 JSON，Prefab 使用原 UUID。相同帧的不同宫格要求合并为九宫，后续转换保留已有宫格轴；普通引用不清零。旧工具生成的切片别名按帧号迁移规则清除，不再新增别名。共享正式帧被意外删除或匹配不唯一时阻断。
- 参考 GUI 的右键流程直接运行 AtlasPacker，另有递归目录、PackerParams 和自动切大图等行为。本工具以 UITex/单图转换为输入，不新增这套图集编辑工作流。
- 正式发布必须能关联客户端 MUI 图集根和原索引配置。独立结果包不修改正式源切图、身份库或 Lua 索引。
- 不新增运行时组件、脚本适配层或依赖库。Creator 资源导入通过不代表原 Lua 业务逻辑已迁移完成。

## 缓存与发布顺序

打包指纹包括工具版本、完整打包规则、原图片/UITex 及其实际 TGA 像素源。缓存分别保存四类资源、四类 META 和源切图哈希；META 重写不触发重新打包，切图丢失可单独导出。

正式事务先发布目录及资源 META，再发布图集、源切图、身份记录和缓存，然后通过原索引程序生成暂存 Lua 并原子替换，最后暴露 Prefab。索引在独立临时目录读取临时配置，保留所有原扫描目录和顺序，原配置不改写。输入或目标发生并发修改、索引异常或最终验证失败时，恢复整个事务；外部修改不会被静默覆盖。

## 验证

```powershell
python -m pytest tests -q
python tests/verify_atlas_parity.py --creator
python tests/verify_atlas_parity.py --case alpha --case single --creator-render
```

可复现脚本使用同版本真实 TexturePacker/ASTC 和参考普通打包入口，覆盖单图、同尺寸 POT/NPOT、不透明、透明，以及复制的正式 RevivePanel、Achievement 样本。比较 PNG、PLIST、JSON、KTX 和四份 META：已有身份要求字节一致，新建随机 UUID 按对应关系归一后比较。

2026-11-03 已完成 7 组真实打包对比；正式旧 UUID/九宫格保留对比通过；19 份 META 经真实 Creator 2.4.9 冷导入及重启后保持字节不变。测试记录生成在 `temp/atlas-parity/<任务ID>/comparison.json`；测试前后核对正式输入、META 和工具哈希，原文件保持不变。

真实 Creator Scene 的 WebGL 渲染另覆盖透明合成及从 PLIST/META 实际导入的九宫格切片，共 6 项像素核对，最大通道差均为 0。证据为 `temp/atlas-parity/7dda0747e1c9/comparison.json`、同目录 `creator-renders/pixel-comparison.json` 和 PNG。实际客户端 RevivePanel UITex 的 8 帧提取、打包及纹理关联检查也通过，原 UITex/TGA 哈希保持不变；记录为 `temp/atlas-uitex-smoke/096b3f5e842b/verification.json`。

发布链回归另覆盖多级输出目录、真实索引程序的完整扫描、坏 META 修复、重复生成不写回、源切图/目录 META 的并发变化，以及索引阶段失败后对切图、目录 META、身份库和缓存的整组恢复。

本次完整单元及集成回归为 **364 项通过**。上述证据目录是本机隔离产物，不随 Git 分发；可使用命令重新生成。
