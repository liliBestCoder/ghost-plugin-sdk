# Target 借用

插件可申请借用用户已有的应用配置。用户在 Ghost 授权窗口选择应用，插件只收到随机 `leaseId`，不获得 Target ID、路径或配置快照。不会创建 Target，也不会改变已有的单开、多开规则。

## 权限与兼容

新增权限 `ghost.target.borrow.v1`（需要 Ghost Proxifier 1.3.0 或更新版本，打包时需指定 `--min-app-version 1.3.0` 或更高），只允许申请借用和归还。修改、启动、停止仍使用原 v1 路由和 `ghost.target.v1` 权限。

| 请求 | 校验 |
| --- | --- |
| 不传 `leaseId` | 原 token 权限和 owner 校验，行为不变 |
| 传 `leaseId` | 原接口权限 + 借用权限 + 当前插件 token 与租约匹配；租约只替代该 Target 的 owner 校验 |
| 空、伪造、过期、其他插件的 `leaseId` | 拒绝，不回退普通权限 |

借用不授予查询、枚举、删除、重命名、修改路径、自启动或所有权的能力。原有查询权限仍只能查询该插件自身 owner 下的 Target。主界面的借用列表和收回接口仅向宿主会话开放。插件创建（`owner` 非空）和借用中的 Target 均禁止开启开机自启动，且不会被 `AutoLaunchScheduler` 自动拉起。

## 接口

均使用 `X-Ghost-Plugin-Token`。错误形状为 `{"status":"error","error":"错误码"}`。以下接口在现有 v1 上扩展，不引入 v2。

### 申请

`POST /api/plugin/v1/targets/borrow`

```json
{"reason":"使用终端执行本次任务"}
```

只能提交非空 `reason`（最多 1024 字节）。用户必须明确选择一个尚未借出的宿主 Target，不能记住或自动批准借用。30 秒未处理则超时。成功返回：

```json
{"status":"ok","leaseId":"随机标识"}
```

插件可保存自己的 `leaseId`。同一插件正常重启后，Ghost 将租约换绑到新 token；旧 token 不再有效。该标识本身不能完成鉴权。

### 修改

`POST /api/plugin/v1/targets/update`

```json
{
  "leaseId":"随机标识",
  "proxyNodeId":"direct",
  "dnsMode":"system",
  "args":"--profile=work",
  "env":{
    "APP_MODE":"sandbox"
  },
  "routing":{
    "processRules":"git.exe=upstream;*=direct",
    "domainRules":"*.example.com=upstream",
    "defaultAction":"direct"
  }
}
```

只有 `proxyNodeId`、`dnsMode`、`routing`、`args`、`env` 五个可选字段允许修改，省略字段保持原值。不得提交 `id`、`targetId`、`path`、`owner`、`autoLaunch` 等其他字段（返回 `lease_field_denied`）。

- `dnsMode`：`system` 或 `dot`。
- `args`：字符串或字符串数组（最多 128 项、总长不超过 8192 字节，禁止 NUL/换行符）。对已知注入/劫持/远程调试/代理与安全绕过类危险参数（如 `--inspect*`、`--remote-debugging-*`、`--gpu-launcher`、`--renderer-cmd-prefix`、`--load-extension`、`--proxy-server`、`--proxy-pac-url`、`--host-resolver-rules`、`--ignore-certificate-errors`、`--disable-web-security`、`--no-sandbox`、`--require`、`--eval`、`-Command`、`-EncodedCommand`、`/c`、`/k`、`-javaagent`、`-Xbootclasspath*` 等；Windows 下 `--`/`-`/`/` 开关前缀等效拦截）做黑名单拦截，命中返回 `dangerous_args_denied`；普通业务参数放行。
  - 数组的每项对应目标程序的一个参数，支持带空格的值和空参数。对识别出的终端和脚本解释器（`cmd`、`powershell`/`pwsh*`、`python*`、`node`、`java`、`bash` 等），插件可以留空，也可以使用与该程序匹配的无参启动或信息开关，例如 cmd 的 `/d`、PowerShell 的 `-noprofile`、Node 的 `--version`。对批处理/脚本文件（`.bat`/`.cmd`/`.ps1`/`.vbs`/`.js`/`.hta` 等）、未展开的 8.3 短名及内置 LOLBins（`mshta`/`rundll32`/`regsvr32`/`wt`/`conhost` 等），禁止传递任何参数（仅允许空参数）。
- `env`：键值均为字符串的对象（最多 64 项；空字符串表示删除该键，按 Windows 环境变量大小写不敏感匹配）。对已知注入/劫持/加载器/信任链类危险键（如 `NODE_OPTIONS`、`NODE_TLS_REJECT_UNAUTHORIZED`、`ELECTRON_RUN_AS_NODE`、`PATH`、`COMSPEC`、`LD_PRELOAD`、`DYLD_INSERT_LIBRARIES`、`PYTHONPATH`、`JAVA_TOOL_OPTIONS`、`DOTNET_STARTUP_HOOKS`、`DOTNET_DIAGNOSTIC_PORTS`、`COR_PROFILER*`、`COMPLUS_*`、`LUA_*`、`WSLENV`、`OPENSSL_CONF`、`GIT_SSH_COMMAND`/`GIT_CONFIG_GLOBAL` 及非 `GHOST_ROUTE_*` 的 `GHOST_*` 内部变量等）做黑名单拦截，命中返回 `dangerous_env_denied`；普通业务变量放行。
  - 自有目标与借用目标的环境变量更新均忽略键名大小写。使用空字符串删除键，合并后的配置最多 64 项。通过 `env` 设置路由变量时适用与 `routing` 相同的规则。
  - 插件写入的环境变量值中，符合环境变量名形态的 `%VAR%` 引用仅允许 Windows 的 `TEMP`、`TMP`、`USERPROFILE`、`LOCALAPPDATA`、`APPDATA`、`PROGRAMDATA` 六个目录模板；其他变量引用返回 `dangerous_env_denied`。普通非变量 `%` 字面量（如 URL 编码 `%20...%21`、`%Y-%m-%d`、`"50% to 100%"`）原样放行。插件发起启动时，Ghost 先解析目录引用，再审批并使用同一份冻结值（Win32 启动跳过二次展开）；借用目标中用户借出前原有且未被插件修改的存量环境变量（如 `%ProgramFiles%`）与路由别名会在启动前安全冻结（排除 `GHOST_*`）并保持兼容。通过 Windows 包激活的应用从保存的配置读取字面值，请为这类目标提供已展开的路径。
- `routing`：仅 `processRules`、`domainRules`、`defaultAction`。规则为 `匹配式=direct|upstream|block`，以 `;` 分隔；规则字符串最多 16384 字节，空字符串清空该组名单。匹配语义沿用现有路由页面，写入内部 `GHOST_ROUTE_*` 路由变量。
- 上游仍须通过现有出网权限和 `grantedUpstreams` 校验，借用不扩大节点访问权限。修改其他字段时也必须有权使用当前节点。

成功只返回 `{"status":"ok"}`，不回传配置。

### 启停

`POST /api/plugin/v1/targets/launch` 或 `/api/plugin/v1/targets/stop`

```json
{"leaseId":"随机标识"}
```

不接受其他业务字段（包括 `args`、`env`、`proxyNodeId`、`dnsMode`、`routing` 等，借用路径返回 `lease_field_denied`，自有 Target 启动路径返回 `launch_field_denied`），不接受指定 PID 或替换 Target。启动仍经过现有精确配置授权（程序、参数、环境、节点），应用实例行为沿用现有逻辑。

宿主侧启动借用中目标时同样执行来源分级与精确配置门禁：
- 仅修改网络路由（`proxyNodeId`、`dnsMode`、`GHOST_ROUTE_*`）且未改动 `args` 与非路由 `env` 时，宿主直接启动不弹窗。
- 当 `args` 或非路由 `env` 偏离借出前快照时：经运行态强校验的官方内置插件（`builtin`）直接放行不弹窗；插件中心（`registry`）与本地开发（`local`）插件共用精确启动配置指纹（`TrustKey`）审批——不勾选记住则每次启动均确认，勾选记住后同一配置不再弹窗，但只要 `args` 或 `env` 发生变动就会重新弹窗确认；审批弹窗与卡片/面板均显式展示插件可信来源徽章。
- 非交互宿主启动入口（卡片分组一键启动、升级后重拉、系统托盘菜单）仅对官方内置插件或已记住该精确配置的借用目标直接启动，未确认过的变更不会静默拉起（托盘场景唤起主界面并提示确认，不阻塞 UI 线程）。

### 归还

`POST /api/plugin/v1/targets/return`

```json
{"leaseId":"随机标识"}
```

Ghost 本地保存借出前的上游、DNS、启动参数与环境变量完整快照，插件不保存快照。

- **借用期间宿主只读锁定**：目标处于借用状态时，宿主所有修改入口（配置、别名、复用 `target.add`）均拒绝写入（返回 `target_borrowed_readonly`），必须先由插件归还或用户点击「收回」恢复原配置一致后，才重新解锁用户编辑。
- 正常归还/收回：恢复整个快照（`nodeId`、`dnsMode`、`args`、`env`）。
- 若存在离线手工编辑 `targets.json` 或旧版本遗留的 `userModified` 租约行：借用方后续修改、启停被拒绝（仅可归还），归还时保留用户手动修改过的字段，但仍按字段与环境变量键（大小写不敏感）清理还原用户未改动过的插件 `args` 与 `env`，防止插件参数永久残留。
- 禁用、卸载、撤销权限或用户主动收回：作废租约，按同一规则恢复。不能通过重启重新激活已收回的租约。
- 进行中的操作完成前保持“正在归还”，不允许重新借出；返回 `lease_return_pending`，宿主继续处理。
- 原节点已经删除、磁盘写入失败：默认保留归还记录并重试，不静默改成直连；仅当用户在宿主主动收回弹窗中二次确认后，宿主收回接口可传 `fallbackDirect: true`，在严格恢复原 `args`/`env` 的前提下切回直连完成收回，避免只读锁定下的死锁。
- 重复归还对同一插件及其当前 token 幂等（本地保留最近最多 256 条归还回执）；其他插件无法利用回执获取授权。

归还恢复的是持久化配置，不会自动结束应用，也不能抹除运行中进程的环境变量。需要清理临时运行环境时，插件应先停止应用再归还。

## 持久化与恢复

租约保存在 Ghost 用户数据目录的 `target_leases.json`，不保存 token 或 token 指纹。更新先保存写入意图，再保存 Target，最后提交租约记录；重启时对照实际配置恢复，并对旧版本写入的不含 `args` 的 `version: 1` 租约行自动按 `expected` 无损补齐原参数与非路由环境变量。记录损坏时拒绝借用、租约操作与自动启动，不覆盖原记录。用户修改标记先于 Target 文件写入，写入失败时也会保守地保留用户修改优先权。

借用信息不进入插件事件流，授权详情仅由宿主会话接收。插件响应与错误不包含路径、环境变量、快照或上游凭据。

常见错误：`lease_denied`、`lease_field_denied`、`launch_field_denied`、`dangerous_args_denied`、`dangerous_env_denied`、`plugin_target_auto_launch_denied`、`target_borrowed_readonly`、`lease_busy`、`lease_unavailable`、`lease_save_failed`、`lease_return_pending`、`lease_restore_failed`、`lease_restore_node_unavailable`、`target_borrowed`、`no_borrowable_target`；此外沿用现有参数、权限、节点和启动授权错误。
