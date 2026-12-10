# Flow Guard API 示例

Python 3.9+ 标准库示例，采用 [MIT](LICENSE)。需 Ghost 1.2.2+ 的 `ghost.stats.v1`、`ghost.ui.v1`、`ghost.log.v1`；推荐使用客户端 1.3.0。

```powershell
python tools/plugin/gpkg.py pack --src examples/flow-guard --out flow-dist --min-app-version 1.3.0
```

从开发者模式本地安装后启用：应出现启动通知，并每十秒记录一次当前插件有权看到的目标组数量。它不创建应用、不开代理隧道、不读取其他插件或用户的目标清单，因此零个目标是正常结果。停用时通过 Windows 命名事件结束，Token 只保留在进程内存中。

独立执行 `python examples/flow-guard/main.py` 只打印使用提示，不会伪造宿主身份。
