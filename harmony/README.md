# 鸿蒙（HarmonyOS）客户端说明

这里是一个 **ArkTS + Web 组件** 的壳工程：把 Loom 工作台（手机版界面）装进原生应用，
首次打开填写后端地址（例如 `http://192.168.1.10:8123`），之后自动记住。

## 为什么需要你本地打包

鸿蒙的 `.hap` / `.app` 安装包必须由 **DevEco Studio + 华为开发者签名证书** 生成，
这一步无法在普通服务器上代替完成。源码已经准备好，签名只需要你在 DevEco 里点几下。

## 打包步骤（约 5 分钟）

1. 安装 [DevEco Studio 5.0](https://developer.huawei.com/consumer/cn/deveco-studio/)（Windows / macOS 均可）。
2. 打开 DevEco Studio → **File → Open**，选择本目录 `harmony/`。
3. 首次打开会提示同步，等 hvigor 同步完成（需要联网）。
4. 右上角 **Project Structure → Signing Configs** → 勾选 `Automatically generate signature`，
   登录华为账号，让 DevEco 自动生成调试证书。
5. 菜单 **Build → Build Hap(s)/APP(s) → Build Hap(s)**，
   产物在 `harmony/entry/build/default/outputs/default/entry-default-signed.hap`。
6. 手机开启「开发者模式 + USB 调试」，用 DevEco 的 Run 直接装到设备；
   或把 `.hap` 发给测试同学，用 `hdc install xxx.hap` 安装。

## 上架 / 正式分发

- 正式包需要 **release 签名**：在 AppGallery Connect 创建应用，申请发布证书与 Profile，
  在 Project Structure → Signing Configs 里选择 release 证书后重新 Build。
- 上架审核时把「后端地址」做成可配置项更容易通过：应用本身不内置服务器地址。

## 与安卓的关系

- HarmonyOS 4.x 及以下可以 **直接安装安卓版 APK**（见 `../android/`），无需重新打包。
- HarmonyOS NEXT（5.0+）不再兼容 APK，请使用本目录的 ArkTS 工程。

## 注意

- 手机与后端必须在同一网络，或后端部署在公网并配置 HTTPS。
- 如果后端是 http 明文地址，鸿蒙 Web 组件默认允许；若被拦截，在后端前面加一层 HTTPS 反向代理即可。
