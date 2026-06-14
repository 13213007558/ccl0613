# 计划：在 Advanced Select README 中添加"多人指派"头像标签选择示例

## Context

`src/plugins/select/README.md` 的 **Common Patterns** 部分目前只有 3 个简短示例（搜索、Tags Mode、API Integration），缺少一个综合性的、贴近真实业务场景的示例。用户希望新增一个"多人指派"（multi-person assignment）示例，展示头像标签选择器，同时覆盖搜索、标签删除、已选计数等核心功能。

## 修改文件

- `src/plugins/select/README.md` — 唯一需要修改的文件

## 具体变更

### 1. 更新目录 (Table of Contents)

在 `- [Common Patterns](#common-patterns)` 之后追加一行：

```
- [Multi-person assignment](#multi-person-assignment)
```

### 2. 在 `## Common Patterns` 小节末尾、`## License` 之前插入新示例

新增内容包含：

- **三级标题**: `### Multi-person assignment`
- **说明文字**: 简述场景（指派任务给多个成员）和功能点（搜索过滤、头像标签、逐个删除、已选计数）
- **完整可复制 HTML 代码块**，关键配置项：
  - `<select multiple>` + `mode: "tags"`
  - `hasSearch: true` + `searchPlaceholder: "Search members..."`
  - `tagsItemTemplate`: 包含 `data-icon`（头像 `<img>`）+ `data-title`（姓名）+ `data-remove`（× 删除按钮）
  - `toggleCountText: "members selected"` + `toggleCountTextMinItems: 2`（启用已选计数）
  - `toggleCountTextPlacement: "postfix"`
  - `toggleCountTextMode: "nItemsAndCount"`
  - 每个 `<option>` 带 `data-hs-select-option` 指定 `icon`（头像 URL）
  - 使用 Preline 风格的 Tailwind CSS 类
- **功能要点说明**（bullet list）：解释搜索、头像标签、删除标签、已选计数分别由哪些配置项驱动

## 验证方式

1. 在本地运行 `npx markdownlint src/plugins/select/README.md`（或类似 linter）确认 Markdown 格式无误
2. 如果项目有构建脚本（如 `npm run build`），运行确认不报错
3. 将新示例的 HTML 复制到浏览器测试页面，确认：
   - 搜索框能过滤成员
   - 选中后显示带头像的标签
   - 点击 × 可删除标签
   - 选中 2 人以上时 toggle 按钮显示 "N members selected"
