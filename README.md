# Ghost Proxifier Plugin SDK

[中文](#中文) · [English](#english)

## 中文

与 Ghost Proxifier 1.3.0 客户端同步的公开插件 SDK，包含打包/签名工具、协议规范和可直接复制的最小模板。

### 先跑通一个插件

在 Windows 上安装 Python 3.9+ 和 Git，然后在同一个工作目录依次运行：

```powershell
git clone https://github.com/liliBestCoder/ghost-plugin-sdk.git
python ghost-plugin-sdk/tools/create_plugin.py my-plugin --id io.github.yourname.my-plugin --name "My plugin"
python ghost-plugin-sdk/tools/plugin/gpkg.py pack --src my-plugin --out dist --min-app-version 1.3.0
```

在 Ghost 中进入 **设置 → 插件设置 → 插件开发者模式**，然后到 **插件中心 → 已安装插件 → 从本地安装**，选择 `dist/io.github.yourname.my-plugin-0.1.0.gpkg` 并启用。模板没有界面，也不申请权限：卡片显示运行中即表示握手成功，停用后应正常停止。

- [完整上手、调试与发布步骤](docs/plugin-sdk/publish-walkthrough.md)
- [最小模板](examples/plugin-template/)：握手、独立运行、Windows 停止事件。
- [API 示例 Flow Guard](examples/flow-guard/)：统计、日志、通知；外部插件统计只覆盖自身有权访问的资源。
- [开发者指南](docs/plugin-sdk/developer-guide.md) / [协议索引](docs/plugin-sdk/README.md)
- [官网插件文档](https://ghostproxifier.com/docs-plugin-sdk.html) / [客户端快速上手](https://ghostproxifier.com/docs-quickstart.html)

### 版本与工具

工具和协议规范从客户端工程导出，同步记录见 [SYNC.md](SYNC.md)。本公开仓库不包含客户端源代码。

- `pack` 和 `check-registry` 只依赖 Python 标准库。
- `keygen`、`sign`、`verify` 和 `verify-sig` 需要 `python -m pip install cryptography`。
- 兼容权限（例如 `stats.read`、`log.write`）继续支持；`upstream.connect` 要求客户端 1.2.1+。
- 标准权限 `ghost.target.v1`、`ghost.upstream.v1`、`ghost.egress.v1`、`ghost.stats.v1`、`ghost.events.v1`、`ghost.ui.v1`、`ghost.log.v1` 及兼容组 `ghost.api.v1` / `ghost.egress` 要求 1.2.2+。
- `ghost.target.borrow.v1`、`ghost.secret_env.v1` 要求 1.3.0+。
- 打包时明确传入 `--min-app-version`；提高版本号不会自动获得用户未授予的权限。
- `upstream.connect` 仅供原生 `.exe` / `runtime.kind: "none"` 使用。

### 上架与反馈

本地开发者模式安装不需要签名。正式发布使用开发者自己的 ECDSA P-256 / SHA-256 密钥签名发布描述；经审核后，官方对登记开发者公钥的注册表作根签名。两层签名的作用不同。

**申请上架统一通过官方开发者 QQ 群 945138408**，提交 `.gpkg`、源码仓库与 Commit、开发者公钥、元数据和权限说明。GitHub issue 用于报告工具或文档问题，不替代上架审核。

私钥保存在插件目录之外，永不提交，也不要在群里发送私钥或实际用户凭据。

### 许可

- SDK 工具、测试和 `examples/` 模板/示例代码（含示例自述文件）：[MIT](LICENSE)。可以据此开发、修改和分发自己的插件，保留许可声明。
- 本 README、`SYNC.md` 和 `docs/` 文档：[CC BY 4.0](docs/LICENSE)，署名 Ghost Proxifier contributors，并标明改动。
- 客户端及独立插件仓库的许可各自独立，本 SDK 的许可不改变它们。

## English

Public SDK synchronized with Ghost Proxifier 1.3.0. It includes packaging/signing tools, protocol specifications and a working bundled template.

Install Python 3.9+ and Git on Windows, then run the three commands above. Enable **Settings → Plugin Settings → Developer Mode** and install the generated `.gpkg` from **Plugin Center → Installed → Install from local**. The minimal template has no UI or requested permissions; its running/stopped card states confirm the lifecycle.

Start with the [walkthrough](docs/plugin-sdk/publish-walkthrough.md), [template](examples/plugin-template/), [API example](examples/flow-guard/) and [developer guide](docs/plugin-sdk/developer-guide.md). The detailed specifications are currently in Chinese.

Legacy permissions remain supported. The standard groups require 1.2.2+, while `ghost.target.borrow.v1` and `ghost.secret_env.v1` require 1.3.0+. Pass the appropriate `--min-app-version` when packing.

Store review is handled through the official developer QQ group **945138408**. Developers sign their release metadata; the maintainer signs the registry that pins developer public keys. Never submit private keys.

Tools, tests and bundled examples are MIT licensed. This README, `SYNC.md` and `docs/` are CC BY 4.0, attributed to Ghost Proxifier contributors. Client and third-party plugin licenses remain separate.
