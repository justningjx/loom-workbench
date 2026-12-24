# 怎么把 Loom 放进你的 GitHub 仓库

代码在我的交付压缩包里（`Loom-工作台-v1.0.0.zip`），**没有**自动出现在你的 GitHub 上：
推送需要你账号的授权，我这边没有、也不该有你的密码或 Token。下面两种方式任选一种，1 分钟搞定。

---

## 方式一：解压后三条命令（推荐）

1. 解压 `Loom-工作台-v1.0.0.zip`，得到 `loom/` 目录。
2. 在 GitHub 网页新建一个**空仓库**（不要勾 Add README / .gitignore），名字例如 `loom-workbench`。
3. 在 `loom/` 目录里执行：

```bash
git init -b main
git add .
git commit -m "feat: Loom 工作台 v1.0.0（对话 / 团队 / 知识库 / 工具 + 四端）"
git remote add origin https://github.com/justningjx/loom-workbench.git
git push -u origin main
```

如果本机装了 `gh`，上面第 2、3 步可以合成一条：

```bash
cd loom
gh repo create loom-workbench --public --source=. --remote=origin --push
```

## 方式二：用我给的 git 包（保留提交历史）

压缩包里有一个 `loom-workbench.bundle`，它就是完整的 git 仓库：

```bash
git clone loom-workbench.bundle loom-workbench
cd loom-workbench
git remote set-url origin https://github.com/justningjx/loom-workbench.git
git push -u origin main
```

---

## 推送之后会发生什么

1. GitHub Actions 自动开始构建（`.github/workflows/build.yml`）：
   - `windows-latest` → `Loom-工作台-1.0.0-安装包.exe` + 便携版
   - `macos-latest` → `Loom-工作台-1.0.0-arm64.dmg` / `-x64.dmg`
   - `ubuntu-latest` → `.AppImage`
   - `android` → `app-debug.apk`
2. 打开仓库的 **Actions** 页 → 点最新一次运行 → 底部 **Artifacts** 下载对应安装包。
3. 想直接发版：`git tag v1.0.0 && git push origin v1.0.0`，
   Release 工作流会把安装包挂到 **Releases** 页面，别人点开就能下。

> 首次跑 Actions 时，Windows/macOS 的安装包约需 6–10 分钟；macOS 包未签名，
> 首次打开需右键 →「打开」。安卓包是 debug 签名，可直接安装测试。

鸿蒙 `.hap` 需要华为开发者证书，必须用 DevEco Studio 打开 `harmony/` 后签名构建，
步骤见 `harmony/README.md`（约 5 分钟）。

---

## 想让我直接推？

可以，但需要你授权一次，两种都行：

- **临时 Token**：GitHub → Settings → Developer settings → Personal access tokens →
  Fine-grained tokens → 只勾这一个仓库的 `Contents: Read and write`，把 Token 发我，
  我推完你立刻在页面上 Revoke。
- **或者你本地执行**：把上面方式一的命令贴进终端，最省事、也最安全。
