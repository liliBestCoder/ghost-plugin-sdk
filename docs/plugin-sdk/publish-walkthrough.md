# 从第一个插件到发布上架

本流程只使用公开仓库。Windows、Git 和 Python 3.9+ 即可开始；Ghost 客户端建议 1.3.0+。Python 应可通过 `python --version` 调用。正式发布另需 `cryptography` 和 GitHub CLI；本地打包不需要这些依赖。

## 1. 创建插件

以下命令在同一个工作目录执行，生成两个并列目录：

```powershell
git clone https://github.com/liliBestCoder/ghost-plugin-sdk.git
python ghost-plugin-sdk/tools/create_plugin.py my-plugin --id io.github.yourname.my-plugin --name "My plugin" --author "Your name"
python ghost-plugin-sdk/tools/plugin/gpkg.py pack --src my-plugin --out dist --min-app-version 1.3.0
```

`yourname` 换成自己的作者标识。ID 至少三段、全小写，上架后保持不变；创建工具会校验清单并拒绝覆盖已有目录。[模板](../../examples/plugin-template/)实际包含在 SDK 中，命令不依赖单独的模板仓库。

模板入口是 `main.py`，无需第三方 Python 库；无界面、不申请权限，也不会在启动时请求代理节点。

## 2. 在客户端验证生命周期

1. 确认 Ghost 客户端和 Python 已安装。
2. **设置 → 插件设置 → 插件开发者模式**：开启本地调试。
3. **插件中心 → 已安装插件 → 从本地安装**：选择 `dist/io.github.yourname.my-plugin-0.1.0.gpkg`。
4. 启用后卡片应显示运行中；停用后应正常停止。没有独立窗口是模板的预期行为。
5. 修改源码后递增 `manifest.json` 的版本、重新打包，再从本地安装新包。测试完毕关闭开发者模式。

没有宿主时，可用 `python my-plugin/main.py` 独立运行；按 Ctrl+C 退出。

## 3. 加入实际能力

[Flow Guard](../../examples/flow-guard/)演示标准 v1 的通知、日志和统计：

```powershell
python ghost-plugin-sdk/tools/plugin/gpkg.py pack --src ghost-plugin-sdk/examples/flow-guard --out flow-dist --min-app-version 1.3.0
```

本地安装后，在启用时确认请求的权限。示例会发送启动通知并周期记录它有权看到的目标组数量。外部插件的标准统计接口只返回自身权限范围内的数据，新插件没有自己的 Target 时显示零是正常的。

- 标准权限组最低版本为 1.2.2；目标借用、secretEnv 最低版本为 1.3.0。
- `upstream.connect` 只能用于直接运行的原生 `.exe`；本 Python 模板不能使用它收养 socket。
- 嵌入式网页、Target 创建和启动等能力见[开发者指南](developer-guide.md)。高危审批接口需给用户留出 30 秒决策窗口，HTTP 超时可设为 35～40 秒。

## 4. 正式发布前准备密钥与源码

先在 GitHub 创建自己的源码仓库，上传可复现构建的源代码。开发者签名用于证明发布描述来自你，官方根签名用于证明注册表认可对应开发者公钥。

在刚才的工作目录执行：

```powershell
python -m pip install cryptography
python ghost-plugin-sdk/tools/plugin/gpkg.py keygen --out ghost-keys
Copy-Item ghost-keys/dev-public.b64 my-plugin/dev-public.b64
python ghost-plugin-sdk/tools/plugin/gpkg.py pack --src my-plugin --out dist --min-app-version 1.3.0
python ghost-plugin-sdk/tools/plugin/gpkg.py sign --key ghost-keys/dev-private.pem --dist dist
python ghost-plugin-sdk/tools/plugin/gpkg.py verify --dist dist --pubkey my-plugin/dev-public.b64
```

密钥目录在插件目录之外。`dev-public.b64` 是公钥，可提交并随包发布；`dev-private.pem` 是私钥，禁止提交、打包、发送到审核群或写入日志。重新执行 `keygen` 不会覆盖已有密钥。

## 5. 发布 GitHub Release

上传公钥与最新源码并记录 Commit SHA。发布标签必须等于 `v<manifest.json 的 version>`。以下示例使用初始版本 `0.1.0`：

```powershell
cd my-plugin
git tag v0.1.0
git push origin v0.1.0
gh release create v0.1.0 ../dist/ghost-plugin.json ../dist/ghost-plugin.json.sig ../dist/io.github.yourname.my-plugin-0.1.0.gpkg --latest --title "v0.1.0" --notes "Initial release"
```

这一步需先通过 `gh auth login` 登录，且当前目录已有自己的 Git 远程仓库。版本或插件 ID 改过时同步替换命令中的值。三个资产必须来自同一次 pack/sign，签名后不要再编辑发布描述。

若自行添加 GitHub Actions，取工具时将 SDK 固定到经验证的 40 位 Commit SHA；私钥仅放在仓库 Secret 中，签名步骤的临时文件位于工作区之外。最小模板不附带未配置的自动发布工作流。

## 6. 提交官方审核

**统一入口：官方开发者 QQ 群 945138408。** GitHub issue 用于问题反馈，不是另一套上架审批流程。提交：

- `.gpkg` 与对应的源码仓库、Commit SHA、构建说明；
- 插件 ID、版本、中英文名称与描述、作者信息、分类、128×128 PNG 图标；
- `dev-public.b64` 公钥、Release 地址和逐项权限用途；
- 不含实际用户凭据的测试步骤、预期结果和联系方式。

官方审核运行行为、权限、源码与构建材料后，对登记开发者公钥的注册表作离线根签名并发布。**不会要求你交出开发者私钥。** 用户安装时依次验证注册表根签名、开发者签名、包大小与哈希等。

## 常见卡点

| 现象 | 检查 |
|---|---|
| `unknown_permission` | 更新 SDK；核对权限拼写，不能只提高客户端版本 |
| `min_app_version_too_low` | 标准组至少 1.2.2，borrow / secretEnv 至少 1.3.0 |
| `entry_kind_unsupported` | Python / Node 入口不能使用原生 socket 的 `upstream.connect` |
| `out_inside_src` | `--out` 目录要在插件源码目录之外 |
| 握手超时 | 首行只写 JSON 回执并 flush；日志不要写到协议 stdout |
| `permission_denied` | 同时核对 manifest、用户实际授权和资源 owner / 上游授权范围 |
| 停用后被强杀 | 等待握手实际给出的 Windows `stopEvent`，不要自己拼事件名 |

完整原因码见 [spec-errors.md](spec-errors.md)。
