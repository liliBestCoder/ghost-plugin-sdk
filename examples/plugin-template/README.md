# Ghost Proxifier 最小插件模板

此模板随公开 SDK 提供，采用 [MIT](LICENSE) 许可。Python 3.9+，无需第三方依赖。默认无界面、不申请 API 权限；启用后保持运行，停用时响应宿主给出的 Windows 停止事件。

从 SDK 根目录的上一级执行：

```powershell
python ghost-plugin-sdk/tools/create_plugin.py my-plugin --id io.github.yourname.my-plugin --name "My plugin"
python ghost-plugin-sdk/tools/plugin/gpkg.py pack --src my-plugin --out dist --min-app-version 1.3.0
```

在 Ghost **设置 → 插件设置** 开启开发者模式，再从 **插件中心 → 已安装插件 → 从本地安装** 导入包。启用后应显示运行中；没有新窗口是预期行为。

独立运行：`python my-plugin/main.py`，Ctrl+C 停止。宿主模式会读取一行 stdin JSON，回复一行并 flush，再等待 `stopEvent`。Token 不输出、不落盘。

修改 `manifest.json` 中的 ID、作者、名称与说明，再加入自己的业务逻辑。ID 上架后不再改变。需要标准 API 的例子见 [Flow Guard](https://github.com/liliBestCoder/ghost-plugin-sdk/tree/main/examples/flow-guard)，完整步骤见 [发布走查](https://github.com/liliBestCoder/ghost-plugin-sdk/blob/main/docs/plugin-sdk/publish-walkthrough.md)。

正式发布时按照走查生成自己的开发者密钥、签名并提交审核；私钥始终保存在插件目录外。
