# HD 工程的 INI 属性映射

目标制作工程为 `JX3Client/Tools/CocosCreator/project_hd`。转换器使用目标工程已有的组件。静态的尺寸、颜色、图片或文字仍保存在 Prefab 中，不能复现的动态行为记录在转换报告里。

## 文字的字体方案和颜色

普通 TTF 文字可同时保存静态 Label 和 `cc.LabelExt` 上的字体方案。源 `FontScheme` 对应目标方案编号，显式 `FontColor` 对应目标颜色表中的名称。转换时核对目标表和字体资源。只有源数据明确指定了颜色，才写入命名颜色覆盖。

例如端游 `TeachingTip.ini` 的 `Text_CoverBag` 使用方案 `22` 和颜色 `yellow2`。制作端可在已有 `cc.LabelExt` 上检查这两项。游戏导出文件里的 `fontScheme.schemeId` 是整数编号，`colorOverride` 是目标颜色表解析出的 RGBA。
