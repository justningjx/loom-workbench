# 仓库状态

代码已经在你的 GitHub 上：

- 仓库：<https://github.com/justningjx/loom-workbench>
- 安装包：<https://github.com/justningjx/loom-workbench/releases/tag/v1.0.0>
- 构建记录：<https://github.com/justningjx/loom-workbench/actions>

## 以后怎么更新

```bash
git clone https://github.com/justningjx/loom-workbench.git
cd loom-workbench
# 改代码……
git add . && git commit -m "说明"
git push
```

发新版：改 `version` 后打 tag 即可，CI 会自动构建四端安装包并挂到 Releases。

```bash
git tag v1.0.1
git push origin v1.0.1
```

> 注意：`.github/workflows/build.yml` 只在打 tag 或手动触发时构建。
> macOS runner 偶尔排队很久（超过 15 分钟会被 GitHub 取消），遇到红叉直接 Rerun 即可。
