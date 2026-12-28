# 示例共享库说明

为避免在仓库中提交任何私人数据或过时副本，本公开预览候选不包含写死的个人共享库目录。

请使用 `init_board.py --with-sample` 在任意空目录一键生成完全匿名的示例库：

```powershell
py -B -X utf8 init_board.py --root ".\examples\generated_sample" --with-sample
```

生成的示例库包含：
- `00_进入必读_AI铁律.md`：通用协作规则模板
- `00_额度与状态.md`：可自由改名的示例成员状态表
- `00_秘书.md`：默认秘书指针
- 2 条完全匿名的示例任务（`T001` 待接手、`T002` 待拍板）与 1 条欢迎简讯

`examples/generated_*/` 已列入 `.gitignore`，不会误提交。
