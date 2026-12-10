# 插件开发规范与入门

适用于 Ghost Proxifier 1.3.0。第一次开发从[可执行上手步骤](publish-walkthrough.md)开始；需要 API 时阅读[开发者指南](developer-guide.md)。

## 一个插件是什么

插件是由宿主独立启动的 Windows 程序。检测 `GHOST_PLUGIN_ID` 判断是否处于宿主模式；宿主模式从 stdin 读取一行 JSON，向 stdout 写一行回执并立即 flush，然后执行自己的工作，按握手中的 `stopEvent` 响应停用。

Token 只能保留在插件进程内存中。页面通过插件自己的后端间接调用 Ghost，不接触 Token。

## 可以直接使用的材料

| 材料 | 内容 |
|---|---|
| [最小模板](../../examples/plugin-template/) | 不申请权限，握手、停止与独立模式 |
| [Flow Guard](../../examples/flow-guard/) | 使用标准 v1 权限调用统计、日志与通知 |
| [创建工具](../../tools/create_plugin.py) | 生成自己的目录和 ID，拒绝覆盖已有目录 |
| [打包与签名工具](../../tools/plugin/gpkg.py) | pack、keygen、sign、verify、check-registry、verify-sig |
| [事件查看器](https://github.com/liliBestCoder/ghost-plugin-events-viewer) | 带嵌入式界面的完整外部示例 |
| [能力示例](https://github.com/liliBestCoder/ghost-plugin-showcase) | 兼容权限与 UI 实现参考，使用时核对其固定 SDK 版本 |

## 规范目录

| 文档 | 内容 |
|---|---|
| [publish-walkthrough.md](publish-walkthrough.md) | 从创建插件到本地安装、签名发布和提交审核 |
| [developer-guide.md](developer-guide.md) | 标准 v1 API、权限、审批、参数与环境限制 |
| [spec-manifest.md](spec-manifest.md) | manifest.json、入口和运行时 |
| [spec-host-protocol.md](spec-host-protocol.md) | stdin/stdout 握手、停止与生命周期 |
| [spec-plugin-api.md](spec-plugin-api.md) | 兼容权限和旧接口，及新 API 的阅读入口 |
| [spec-target-borrowing.md](spec-target-borrowing.md) | 1.3.0 的目标借用与归还 |
| [spec-release.md](spec-release.md) | 两层签名、Release 资产和注册表 |
| [spec-license.md](spec-license.md) | 付费插件的许可协议，与 SDK 代码许可相互独立 |
| [spec-store-bridge.md](spec-store-bridge.md) | 商店网页桥协议 |
| [spec-errors.md](spec-errors.md) | 错误码 |
| [spec-limits.md](spec-limits.md) | 数值上限和超时 |

开发者模式仅省略本地包的发布签名验证，仍执行包结构、权限和运行时检查。首次开发推荐客户端 1.3.0+，并使用 `--min-app-version 1.3.0` 打包。

## 许可

本文和本目录文档由 Ghost Proxifier contributors 按 [CC BY 4.0](../LICENSE) 提供。工具和示例按 [MIT](../../LICENSE) 提供。部分规范保留客户端内部实现的文件名作说明，这些文件不属于公开 SDK；完成上述上手流程不需要私有仓库。
