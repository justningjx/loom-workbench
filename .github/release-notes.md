## Loom 工作台 v1.0.0

一句话：装好就能聊，不填密钥也能先试（演示模式），填上任意 OpenAI 兼容接口就变成真智能体。

| 文件 | 平台 | 用法 |
| --- | --- | --- |
| `Loom-Workbench-1.0.0-Setup-x64.exe` | Windows 10/11 x64 | 双击安装，开始菜单出现「Loom 工作台」 |
| `Loom-Workbench-1.0.0-Portable-x64.exe` | Windows 10/11 x64 | 免安装，双击即用 |
| `Loom-Workbench-1.0.0-mac-arm64.dmg` | macOS（Apple 芯片 M1–M4） | 未签名：右键 →「打开」 |
| `Loom-Workbench-1.0.0-mac-x64.dmg` | macOS（Intel） | 同上 |
| `Loom-Workbench-1.0.0-linux-x86_64.AppImage` | Linux x86_64 | `chmod +x` 后直接运行 |
| `Loom-Workbench-1.0.0-android-debug.apk` | 安卓 7.0+ | 直接安装（debug 签名）；首次打开填服务器地址 |
| `loom-harmony-source.zip` | 鸿蒙 | 用 DevEco Studio 打开 → 自动签名 → 构建 `.hap` |

桌面端内置 Python 后端，安装包体积大（100 MB+）属于正常现象：它把运行时、FastAPI、知识库引擎全打进去了，装完不用再装 Python。

手机端是「客户端」形态：需要桌面端或服务器上先跑起 Loom（`./run.sh`），然后在 App 里填局域网地址，例如 `http://192.168.1.10:8123`。
