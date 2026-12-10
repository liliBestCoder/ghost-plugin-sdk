# Ghost Proxifier 插件开发者全景指南 (Plugin Developer Guide)

> 本指南专为 Ghost Proxifier 插件开发者编写。从底层运行机制、权限模型、API 交互，到工具链与发布上架，提供全流程、面向实战的技术指引。

---

第一次开发请先完成 [创建、打包和本地安装](publish-walkthrough.md)。工具与模板采用 [MIT](../../LICENSE)，本指南采用 [CC BY 4.0](../LICENSE)。

## 一、 插件类型与运行体系深度解析

Ghost Proxifier 采用现代微内核与插件化架构。在开发插件前，首先必须理解插件的分级体系、进程模型以及凭据传递机制。

```text
 ┌────────────────────────────────────────────────────────────────────────┐
 │                      Ghost Proxifier 主进程                            │
 │          (WinMain / Supervisor / Control API 127.0.0.1:23551)          │
 └───────────────────────────────────┬────────────────────────────────────┘
                                     │ 管道监控与生命周期守护
                                     ▼
 ┌────────────────────────────────────────────────────────────────────────┐
 │                   宿主托管进程 (ghost_plugin_host.exe)                   │
 └───────────────────┬────────────────────────────────┬───────────────────┘
                     │ stdin 握手注入 (Token / API)     │ Low-IL 沙箱限制
                     ▼                                ▼
       【内置特权插件 (Builtin)】              【外部沙箱插件 (External)】
       • 随主程序安装分发                      • 商店下载 (.gpkg) 或 本地导入
       • 编译期 SHA-256 固化白名单              • 开发者签名 + 官方根签名注册表
       • 全局命名空间 (Global)                 • 属主单向隔离 (Owner-Only)
       • 全面掌控所有目标与出口                  • 严格受权限组约束，高危操作二次审批
```

### 1.1 插件的两大分类：内置插件 vs 外部插件

Ghost Proxifier 中的插件严格划分为两个信任层级（Two-Tier Trust Architecture）：

1. **内置插件 (Tier 1: Builtin / In-Tree)**
   - **分发方式**：随 Ghost Proxifier 安装包自带，存放于只读安装目录（`<InstallDir>\plugins\builtin\<id>\`）。
   - **信任与校验**：主程序在编译期固化内置插件二进制文件的 SHA-256 哈希白名单（`trust_chain.h` 中的 `kBuiltinWhitelist`）。启动前必须经过物理路径与哈希双重比对，不允许任何伪造。
   - **拥有能力**：天然享有**全局共享命名空间 (Global)**。可以读取、调度、管理系统内**所有的 Target（受管目标进程）**和**所有的 Upstream（用户配置的上游节点）**，无需用户单独审批即可静默调度。
2. **外部插件 (Tier 2: External / Standard / Out-of-Tree)**
   - **分发方式**：通过官方插件商店下载安装（`registry`），或在开发者模式下从本地 `.gpkg` 导入（`local`）。存放于用户数据目录（`%LOCALAPPDATA%\GhostProxifier\plugins\<id>\`）。
   - **信任与校验**：依赖 注册表根签名与开发者 ECDSA P-256 / SHA-256 发布签名验证。
   - **拥有能力**：受**属主单向隔离命名空间 (Owner-Only)** 约束。外部插件只能读写、更新、启停**自己名下创建的资源 (`owner == caller.id`)**，严禁窥探或篡改其他插件或用户的全局配置。

### 1.2 进程拓扑：插件是谁拉起来的？

很多开发者会好奇：插件是一个 DLL 注入到主进程，还是一个独立进程？
答案是：**绝对的独立子进程！第三方代码永不进入主进程内存空间。**

- **启动调用链路**：
  `ghost_proxifier.exe` (主进程) ➔ `supervisor.cpp` (监督器) ➔ 启动 `ghost_plugin_host.exe` (插件宿主进程) ➔ 拉起具体插件子进程。
- **Job Object 物理绑定**：
  `ghost_plugin_host.exe` 在启动插件时，会使用 `CREATE_SUSPENDED` 挂起进程，将其加入 Windows Job Object（设置了 `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`），然后再 `ResumeThread`。这保证了一旦宿主退出或发生崩溃，所有插件子进程会被 Windows 内核强制一次性回收，**绝不会在后台残留僵尸进程**。
- **Low-IL 与特权剥离沙箱**：
  外部插件默认在受限令牌（Restricted Token）与低完整性级别（Low-IL `S-1-16-4096`）下运行，受 Windows 内核的 `No-Write-Up` 策略保护。插件无法写入当前用户的中高完整性文件目录，彻底隔绝恶意代码修改宿主配置。

### 1.3 Token 体系与注入机制（为什么不用命令行或环境变量？）

Ghost Proxifier 系统中存在三种 Token，各司其职：
1. `X-Ghost-Token`：主界面（UI WebView）专用的全权会话 Token，外部插件绝对无法获取。
2. `X-Ghost-Host-Token`：宿主管理进程特权 Token，仅用于握手与宿主健康同步。
3. `X-Ghost-Plugin-Token`：宿主为每个插件独立签发的 128 位随机 GUID Token。

#### Token 是如何注入到插件里的？
**答案是：严格通过进程的 `stdin`（标准输入流）第一行 JSON 握手下发！**

```text
宿主 (ghost_plugin_host) ──[ stdin 第一行 JSON 握手数据 ]──▶ 插件子进程
  {
    "v": 1,
    "pluginId": "io.github.yourname.my-plugin",
    "token": "4a7f9b8c-1234-5678-abcd-ef0123456789",   <--- 插件临时凭据
    "apiBase": "http://127.0.0.1:23551",
    "dataDir": "C:\\Users\\...\\AppData\\Local\\GhostProxifier\\data\\...",
    "stopEvent": "GhostPluginStop_..."
  }
```

#### 为什么绝不通过命令行或环境变量传 Token？
- **命令行传参（Command-Line Args）极度危险**：Windows 下同一登录会话中的任何普通进程，都可以通过 WMI 查询、`Process Explorer`、或读取目标进程的 PEB（`Process Environment Block`）轻松查看到完整的启动命令行。如果把 Token 写在命令行参数里，等同于向本机所有运行中的程序明文广播凭据！
- **环境变量（Environment Variables）存在继承泄漏**：环境变量极其容易在调用系统 API、启动子进程时被隐式继承或扩散，同样可通过 PEB 读取。
- **通过匿名管道 `stdin` 注入**：数据只在主宿主与插件两个进程的内核缓冲区中瞬时流转，不落盘、不广播，由插件在内存中解析持有，重启即换。

### 1.4 内置插件 vs 外部插件：核心差异矩阵

| 特性维度 | Tier 1: 内置特权插件 (`builtin`) | Tier 2: 外部沙箱插件 (`external` / `local`) |
| :--- | :--- | :--- |
| **部署位置** | `<InstallDir>\plugins\builtin\<id>\` (只读) | `%LOCALAPPDATA%\GhostProxifier\plugins\<id>\` |
| **完整性校验** | **编译期 SHA-256 固化白名单** | 开发者签名 + 官方根签名注册表 |
| **运行凭据** | 签发 `Builtin` 标记的特权 Token | 签发 `Standard` 标记的普通 Token |
| **资源命名空间** | **全局命名空间 (Global)** | **严格属主隔离 (Owner-Only)** |
| **Target 目标权限**| 可直接控制、启停系统中任意 Target | 只能管理自己名下的 Target；启动需用户原生弹窗审批 |
| **Upstream 节点权限**| 自由调度全局节点 | 只能 CRUD 属于自己的节点；节点账密明文恒被脱敏为 `******` |
| **外网出网权限** | 天然拥有出网能力 | 默认**严禁向外联网**，必须显式申请 `ghost.egress.v1` |
| **生命周期** | 随 Ghost 主程序升级，不可删除（仅可禁用） | 独立生命周期，用户可随时安装、升级、卸载 |
| **最低版本要求** | 随主程序发行 | 基础 v1 权限组最低需 **Ghost Proxifier 1.2.2**；`ghost.target.borrow.v1` 与 `ghost.secret_env.v1` 最低需 **1.3.0** |

### 1.5 为什么做这种分级别与多权限隔离？（架构与设计初衷）

在讨论安全边界前，首先需要厘清产品定位：**浏览器的软硬件指纹伪装（如 Canvas、WebGL、User-Agent 等）通常交由专业的指纹浏览器处理，而 Ghost Proxifier 专注于系统底层的 Winsock 接管与进程级网络流量治理**。

之所以在插件架构上做如此严密的分级信任（Tier 1 内置 / Tier 2 外部）与多权限组隔离，主要源于以下四个核心业务场景的深层考量：

1. **IP 层级的纯净与精准隔离 (IP-Level Isolation)**：
   - 用户往往在 Ghost Proxifier 中为不同的业务进程（如多个海外电商 ERP、自动化同步脚本、桌面 RPA 客户端、命令行工具）分别绑定了不同的出口 IP（包括昂贵的独享原生住宅 IP）。
   - 插件分级隔离确保：外部插件只能管理自己名下的 Target 和 Upstream，**绝对无法越权篡改其他业务进程的路由规则，更不能偷跑或串用其他进程的独立 IP**，从网络底层杜绝因 IP 混乱导致的交叉污染或关联事故。

2. **企业安全审计与高价值凭据保护 (Enterprise Security & Compliance)**：
   - 企业团队内部通常共享配置了高价值上游节点，但日常使用的扩展插件可能来自第三方社区或外部开发者。
   - 外部沙箱插件受“凭据只写不读”原则约束，读取节点时密码恒被强行脱敏为 `******`，彻底封死第三方插件或后门脚本窃取企业代理账密的可能；同时，插件拉起进程、建立隧道等高危动作均会产生明确的审计日志，并在首次触发时由系统原生弹窗要求人工审批。

3. **开发者日常 Vibe 编程与工具链扩展 (Developer Vibe Coding & Tooling)**：
   - 现代开发者在本地编写自动化脚本、调试网络工具、接入本地 AI Agent 或开发特定仪表盘时，追求极简、敏捷的“Vibe 开发”体验。
   - 插件作为独立子进程运行在 Windows Job Object 与 Low-IL 沙箱内，崩溃或死锁由宿主与内核即时回收，不会拖垮 Ghost 宿主或影响其他插件；开发者可以大胆试用第三方插件或快速原型迭代，而无需担心插件代码写崩后破坏本机系统环境或覆盖关键配置文件。

4. **多个 VPN / 代理客户端混用共存场景 (Multi-Proxy / VPN Coexistence)**：
   - 开发者与网络工程师的工作机上常常同时运行着科学上网工具软件、公司内部商业 VPN 等多种代理软件。这类软件常因争夺系统全局代理设置（System Proxy）或 TUN/TAP 虚拟网卡而产生冲突、断网甚至路由环路。
   - Ghost Proxifier 采用细粒度的进程级精准接管，不篡改系统全局网络栈。通过限制外部插件随意操作网络出网（`ghost.egress.v1` 闸门），避免插件私自劫持全局流量或制造网络环路，确保多代理软件在同一宿主机上和谐共存。

### 1.6 嵌入式 UI (Embedded UI) 运行与集成规范

当插件在 `manifest.json` 中配置 `"ui": { "embedded": true }` 时，Ghost Proxifier 支持在主界面的插件卡片中通过 `<iframe>` 嵌入插件自己的可视化页面：

```text
 ┌────────────────────────────────────────────────────────┐
 │            Ghost Proxifier 主界面 (WebView2)            │
 │  ┌──────────────────────────────────────────────────┐  │
 │  │ 插件管理面板                                     │  │
 │  │  ┌────────────────────────────────────────────┐  │  │
 │  │  │ <iframe> (加载 uiUrl: 127.0.0.1:<port>/...) │  │  │
 │  │  └────────────────────────────────────────────┘  │  │
 │  └──────────────────────────────────────────────────┘  │
 └───────────────────────────┬────────────────────────────┘
                             │ HTTP 请求 (受 CSP frame-ancestors 保护)
                             ▼
 ┌────────────────────────────────────────────────────────┐
 │           插件内置本地 HTTP 服务 (监听动态端口 0)         │
 └────────────────────────────────────────────────────────┘
```

1. **端口动态分配 (Port 0)**：插件内置的本地 Web 服务必须绑定到回环地址 `127.0.0.1` 且端口指定为 `0`（由 Windows 内核随机分配未占用端口）。**严禁硬编码固定端口，严禁使用 80 端口与 Ghost 自身的 23551 端口**（宿主安全策略会直接拒绝加载）。
2. **握手回执携带 `uiUrl`**：插件在从 `stdin` 读取完宿主握手帧后，向 `stdout` 输出的第一行 JSON 回执必须携带 `uiUrl` 属性：
   ```json
   {"v": 1, "ok": true, "uiUrl": "http://127.0.0.1:53211/"}
   ```
   若未提供 `uiUrl` 或 URL 不合法（例如非 127.0.0.1 协议），宿主将丢弃该属性并按无界面插件处理。
3. **安全隔离准则 (CSP & Token 防泄露)**：
   - **严格跨源隔绝**：插件前端页面绝对不能直接获取或持有 Ghost 的主凭据或插件 Token！前端如需与 Ghost 数据联动，必须请求插件自己的本地 HTTP 服务接口，由插件后端完成鉴权与校验后代调 Ghost Control API 并过滤结果。
   - **CSP 防嵌入劫持**：插件本地 HTTP 服务的静态资源应配置 `Content-Security-Policy`，设置 `frame-ancestors http://127.0.0.1:23551`（取自握手中的 `apiBase`），防止任意非授权网页嵌入该面板。
   - **DNS Rebinding 防护**：插件本地 HTTP 服务应严格校验请求的 `Host` 头是否等于 `127.0.0.1:<port>`，拒绝来自外部恶意域名的跨站请求。

---

## 二、 外部插件权限申请与 API 运行机制

### 2.1 权限申请完整生命周期

外部插件必须遵循**“按需声明、用户授权、动态校验”**的原则：

```text
 ┌────────────────────────────────────────────────────────┐
 │ 1. 清单声明: 在 manifest.json 中声明 permissions 列表   │
 └───────────────────────────┬────────────────────────────┘
                             │
                             ▼
 ┌────────────────────────────────────────────────────────┐
 │ 2. 用户授权: 安装/启用插件时，系统弹出原生卡片逐项确认   │
 │    (针对 Data 流量捕获与 Egress 出网权限会有高危警告)    │
 └───────────────────────────┬────────────────────────────┘
                             │
                             ▼
 ┌────────────────────────────────────────────────────────┐
 │ 3. 运行时闸门: API 网关按调用者身份与权限表执行鉴权     │
 │    (未授权接口直接返回 HTTP 403 permission_denied)      │
 └───────────────────────────┬────────────────────────────┘
                             │
                             ▼ (高敏感操作触发)
 ┌────────────────────────────────────────────────────────┐
 │ 4. 动态二次审批: 首次拉起目标/建上游节点/建立隧道时     │
 │    宿主弹出原生窗口要求人工审批 (最长等待 30 秒)        │
 └────────────────────────────────────────────────────────┘
```

> **高危动作运行时二次审批 (Runtime Approval) 核心机制**：
> 1. **受控命令范围**：对于 `plugin.target.launch`（启动受管进程）、`plugin.upstream.create`（添加代理出口）、`plugin.tunnel.connect`（发起代理隧道）等高敏感动作，即使插件清单中已声明对应权限，首次触发时仍会触发系统原生确认弹窗让用户核对执行快照（如完整路径、命令行参数、出口节点地址等）。
> 2. **30 秒等待超时**：系统等待用户人工决策的超时时间上限为 **30 秒 (`kApprovalTimeoutSec = 30`)**。用户若在 30 秒内点击“允许”，则 API 继续执行并返回成功；若点击“拒绝”，API 立即返回 `approval_denied`；若超时未操作，系统自动撤销审批并返回 `approval_timeout`。
> 3. **并发限制**：每个插件同一时刻仅允许存在 **1 个在途审批请求 (`kMaxPluginApprovals = 1`)**。若在上一个审批未完成时再次并发发起高危操作，网关会直接返回 `busy` 或 `rate_limited`。
> 4. **客户端超时配置原则**：**插件在调用上述三类高敏接口时，HTTP 客户端请求超时（Timeout）必须设置为 35~40 秒以上！** 若错误使用常规的 5 秒超时，将导致在用户还未来得及点击确认时，客户端就因套接字超时而提前断开并抛出异常。

### 2.2 多版本权限组与 API 命令映射表

为防止旧版插件在客户端版本升级时发生“静默提权”，Ghost Proxifier 自 1.2.2 起引入了**版本化权限组（Capability Bundles）**。
开发者在 `manifest.json` 中声明权限名，API 网关只放行该权限名对应的后端命令集合（默认拒绝一切未映射命令）：

#### 1. v1 标准权限组（推荐）

| 权限组名称 (Permission) | 对应放行的底层命令 (Commands) | 允许调用的核心 API 路径 | 权限敏感度与说明 |
| :--- | :--- | :--- | :--- |
| **`ghost.target.v1`** | `plugin.target.create`<br>`plugin.target.update`<br>`plugin.target.list`<br>`plugin.target.launch`<br>`plugin.target.stop`<br>`plugin.target.remove` | `POST /api/plugin/v1/targets/create`<br>`POST /api/plugin/v1/targets/update`<br>`GET /api/plugin/v1/targets/list`<br>`POST /api/plugin/v1/targets/launch`<br>`POST /api/plugin/v1/targets/stop`<br>`POST /api/plugin/v1/targets/remove` | **高敏感**。管理自身名下的受控目标程序。启动需要用户批准启动快照（30 秒超时）。 |
| **`ghost.target.borrow.v1`** | `plugin.target.borrow`<br>`plugin.target.return` | `POST /api/plugin/v1/targets/borrow`<br>`POST /api/plugin/v1/targets/return` | **高敏感**。需要 Ghost Proxifier 1.3.0 或更新版本，并在打包时指定 `--min-app-version 1.3.0` 或更高。申请临时借用用户选定的宿主目标（配合 `ghost.target.v1` 与 `leaseId` 调 `update`/`launch`/`stop`），完整规范见 [`spec-target-borrowing.md`](spec-target-borrowing.md)。 |
| **`ghost.secret_env.v1`** | `plugin.secret.put`<br>`plugin.secret.list`<br>`plugin.secret.delete` | `POST /api/plugin/v1/secrets/put`<br>`GET /api/plugin/v1/secrets/list`<br>`POST /api/plugin/v1/secrets/delete` | **高敏感**。需要 Ghost Proxifier 1.3.0 或更新版本，并在打包时指定 `--min-app-version 1.3.0` 或更高。保险箱由 Watchdog 服务加密存储。`put` 接收 `value` 和可选的 `label`，返回 `secretId`。`list` 仅返回元数据。`delete` 按 `secretId` 删除凭据及其绑定。搭配 `ghost.target.v1` 时，可通过目标的 `secretEnv` 字段按环境变量名和获准的 exe 绑定凭据。 |
| **`ghost.upstream.v1`** | `plugin.upstream.create`<br>`plugin.upstream.list`<br>`plugin.upstream.delete` | `POST /api/plugin/v1/upstream/create`<br>`GET /api/plugin/v1/upstream/list`<br>`POST /api/plugin/v1/upstream/delete` | **高敏感**。增删查自身专用的上游节点。节点账密在查询时恒被脱敏为 `******`。创建需要用户审批。 |
| **`ghost.egress.v1`** | `plugin.tunnel.connect` | `POST /api/plugin/v1/tunnel/connect` | **极高敏感**。通过代理出口发起底层网络出网连接。仅限原生 x64 可执行程序收养 socket。 |
| **`ghost.stats.v1`** | `plugin.stats.overview`<br>`plugin.stats.latencies` | `GET /api/plugin/v1/stats/overview`<br>`GET /api/plugin/v1/stats/latencies` | **低敏感**。读取自身进程的流量监控、CPU/内存统计与节点延迟。`env` 字段会被强制剥离。 |
| **`ghost.events.v1`** | `events.stream` | `GET /api/plugin/v1/events/stream`<br>`GET /events?after=<seq>` | **中敏感**。订阅实时 SSE 事件流。默认仅接收控制面（Control Plane）事件。 |
| **`ghost.ui.v1`** | `plugin.ui.toast` | `POST /api/plugin/v1/ui/toast` | **低敏感**。向 Ghost 界面投递纯文本 Toast 通知（防 XSS）。 |
| **`ghost.log.v1`** | `plugin.log.ingest` | `POST /api/plugin/v1/log/ingest` | **低敏感**。向系统主日志写入插件运行日志，强制打标 `src=Plugin`。 |

#### 2. 兼容与细粒度权限

| 权限组名称 (Permission) | 对应放行的底层命令 (Commands) | 允许调用的核心 API 路径 | 权限敏感度与说明 |
| :--- | :--- | :--- | :--- |
| **`ghost.api.v1`** | 只读聚合包 (`config.get`, `stats.processes`, `node.latencies`, `stats.throughput`, `log.ingest`, `plugin.icon`) | `/config`<br>`/process-stats`<br>`/latencies`<br>`/throughput-history`<br>`/api/log-ingest`<br>`/api/plugins/icon` | **只读兼容**。早期全量监控与脱敏配置读取（注意：不包含任何写权限或出网权限）。 |
| **`upstream.connect`** | `upstream.list`<br>`upstream.tunnel` | `GET /api/upstream/list`<br>`POST /api/upstream/tunnel` | **兼容出网**。早期版本代理出网接口。 |
| **`ghost.egress`** | `upstream.tunnel` | `POST /api/upstream/tunnel` | **兼容出网**。允许调用底层 `upstream.tunnel` 隧道接口。 |
| **`events.read.data`** | `events.stream` | `GET /events?after=<seq>` | **极高敏感**。开放数据面（Data Plane）事件，包括实时域名 DNS 解析明文与网络连接目标 IP。 |
| **`events.read.control`** | `events.stream` | `GET /events?after=<seq>` | **中敏感**。仅开放控制面事件。 |
| **`stats.read`** | `stats.processes`<br>`node.latencies`<br>`stats.throughput` | `/process-stats`<br>`/latencies`<br>`/throughput-history` | **只读监控**。读取全局进程状态、节点延迟与带宽吞吐历史。 |
| **`config.read`** | `config.get` | `/config` | **只读配置**。读取脱敏后的配置信息。 |
| **`log.write`** | `log.ingest` | `/api/log-ingest` | **只写日志**。向日志总线投递审计条目。 |
| **`plugin.assets`** | `plugin.icon` | `/api/plugins/icon?id=<id>` | **低敏感**。读取插件自身的图标静态字节。 |

---

## 三、 插件 API 接口速查字典

所有插件 API 请求均采用 HTTP/1.1，固定调用规范如下：
- **Base URL**：必须动态提取握手中的 `apiBase`（例如 `http://127.0.0.1:23551`），切勿硬编码。
- **认证请求头**：必须携带 `X-Ghost-Plugin-Token: <握手中的 token>`。
- **调用预算（Rate Limit）**：每个插件独立计算，基础限流为 **20 次/秒（突发 100 次）**。超限返回 HTTP 429 `rate_limited`。

### 3.1 目标进程管理 (Target API)

> ⚠️ **上游节点级联权限规则**：
> 在创建或更新 Target 时，若 `proxyNodeId` 为 `"direct"`（本地直连），仅需 `ghost.target.v1` 权限；**若 `proxyNodeId` 为具体上游节点（如 `"node-xxx"`），插件必须同时申请拥有 `ghost.egress.v1` 权限，且该节点必须位于用户授权的 `grantedUpstreams` 名单中**，否则服务端将直接返回 `permission_denied`。
>
> ⚠️ **`exePath`、`args`、`env` 与分流路由安全约束（同时适用于自有目标与借用目标）**：
> - **`exePath`**：禁止引号、换行、NUL、路径段尾随 `.`/空格及 NTFS ADS（非盘符 `:`），违者返回 `invalid_exe_path`。
> - **`args`**：支持字符串或字符串数组（数组最多 128 项、序列化总长上限 8192 字节，禁止 `\r`/`\n`/`\0`；数组按 Win32 `ArgvQuote` 编码，保留带空格值与空参数）。黑名单拦截已知远程调试、进程启动器劫持、代码预加载及代理/TLS/沙箱绕过开关（如 `--inspect*`、`--remote-debugging-*`、`--gpu-launcher`、`--renderer-cmd-prefix`、`--load-extension`、`--proxy-server`、`--proxy-pac-url`、`--host-resolver-rules`、`--ignore-certificate-errors`、`--disable-web-security`、`--no-sandbox`、`--require`/`--eval`、`-Command`/`-EncodedCommand`、`/c`/`/k`、`-javaagent`、`-Xbootclasspath*` 等；Windows 下 `--`/`-`/`/` 前缀等效拦截），命中返回 `dangerous_args_denied`。对识别出的终端和脚本解释器（`cmd`、`powershell`/`pwsh`、`python*`、`node`、`java`、`bash` 等）仅允许对应的无参启动/信息开关；批处理与脚本文件（`.bat`/`.cmd`/`.ps1`/`.vbs`/`.js`/`.hta` 等）、未展开的 8.3 短名及内置 LOLBins（`mshta`/`rundll32`/`regsvr32`/`wt`/`conhost` 等）禁止传参。
> - **`env`**：键值均为字符串的对象（合并后最多 64 项、单值上限 16384 字节；大小写不敏感匹配；更新时传空字符串 `""` 表示删除该键，可用于清理存量禁用键）。黑名单拦截注入/加载器/信任链类危险键（如 `NODE_OPTIONS`、`NODE_TLS_REJECT_UNAUTHORIZED`、`ELECTRON_RUN_AS_NODE`、`PATH`、`COMSPEC`、`LD_PRELOAD`、`PYTHONPATH`、`JAVA_TOOL_OPTIONS`、`DOTNET_STARTUP_HOOKS`、`COR_PROFILER*`、`COMPLUS_*`、`LUA_*`、`WSLENV`、`OPENSSL_CONF`、`GIT_SSH_COMMAND`/`GIT_CONFIG_GLOBAL` 及除下方 3 个路由键之外的所有 `GHOST_*` 内部变量），命中返回 `dangerous_env_denied`。
> - **目录模板变量**：`env` 值中符合环境变量名形态的 `%VAR%` 引用仅允许 6 个目录模板：`%TEMP%`、`%TMP%`、`%USERPROFILE%`、`%LOCALAPPDATA%`、`%APPDATA%`、`%PROGRAMDATA%`（由宿主在启动审批前一次性展开并冻结，防止审批值与启动值不一致）；引用其他系统/内部变量返回 `dangerous_env_denied`；普通非变量 `%` 字面量（如 URL 编码 `%20...%21`、`%Y-%m-%d`、`"50% to 100%"`）原样放行。
> - **分进程 / 分域名路由变量**：可在 `env` 中指定 `GHOST_ROUTE_PROCESS`、`GHOST_ROUTE_DOMAIN`、`GHOST_ROUTE_DEFAULT`（借用目标也可直接通过 `routing` 对象传入）。规则语法为 `;` 分隔的 `匹配式=direct|upstream|block`（如 `"git.exe=upstream;*=direct"`、`"*.example.com=upstream;*.internal=direct"`），`GHOST_ROUTE_DEFAULT` 仅接受 `direct`/`upstream`/`block`；禁止 `%...%` 模板，非法语法返回 `invalid_routing`。
> - **宿主侧启动门禁与共享信任**：非内置插件创建的 Target 无论由插件通过 `plugin.target.launch` 拉起，还是由用户从宿主界面/托盘/卡片组/升级重拉入口启动，均执行同一套精确启动配置审核（即使 `args` 与 `env` 为空亦需首次确认，因为 `exePath` 由插件写入）；用户勾选记住后在两侧共享同一 `target.launch` 精确配置信任，任一参数、环境变量、出口节点或 DNS 模式变化后立即失效重审。卡片组、托盘与升级重拉等非交互入口遇到未记住的插件目标时跳过或唤起主界面确认，绝不静默拉起。
> - **禁止开机自启动**：所有插件创建或借用中的目标均禁止开启 `autoLaunch: true`（返回 `plugin_target_auto_launch_denied`），且不会被 `AutoLaunchScheduler` 自动拉起。

#### 1. 创建受管目标 `POST /api/plugin/v1/targets/create`
- **Request Body**:
  ```json
  {
    "name": "自动化采集器",
    "exePath": "C:\\Program Files\\MyTool\\scraper.exe",
    "args": ["--port", "8080", "--silent"],
    "proxyNodeId": "direct",
    "dnsMode": "dot",
    "env": {
      "APP_ENV": "production",
      "APP_CACHE_DIR": "%LOCALAPPDATA%\\MyTool\\cache",
      "GHOST_ROUTE_DOMAIN": "*.example.com=upstream;*.internal=direct",
      "GHOST_ROUTE_DEFAULT": "direct"
    }
  }
  ```
- **Response Body**:
  ```json
  {
    "status": "ok",
    "targetId": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "owner": "io.github.yourname.my-plugin"
  }
  ```
- **常见错误**：`missing_exe_path`、`invalid_exe_path`、`invalid_args`、`dangerous_args_denied`、`invalid_env`、`dangerous_env_denied`、`invalid_routing`、`permission_denied`、`upstream_not_found`。

#### 2. 更新受管目标 `POST /api/plugin/v1/targets/update`
- **说明**：更新自有目标的 `name`、`proxyNodeId`、`dnsMode`（`system` 或 `dot`）、`args` 与 `env`（`env` 传 `""` 删除对应键，忽略键名大小写）。启动参数和环境变量在下次启动时生效；更换执行文件需要重新创建目标。仅允许上述字段与 `targetId`/`id`/`autoLaunch`（`autoLaunch: true` 被拒），提交其他字段（如 `exePath`/`path`/`owner`）返回 `update_field_denied`。
  > 如需修改借用目标，请改传 `leaseId`（详见 [`spec-target-borrowing.md`](spec-target-borrowing.md)），此时支持 `proxyNodeId`、`dnsMode`、`args`、`env` 与专用 `routing` 字段。
- **Request Body**:
  ```json
  {
    "targetId": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "name": "自动化采集器 (新名称)",
    "args": ["--profile", "Work Profile"],
    "proxyNodeId": "direct",
    "dnsMode": "system",
    "env": {
      "APP_ENV": "staging",
      "OLD_TEMP_KEY": "",
      "GHOST_ROUTE_PROCESS": "git.exe=upstream;*=direct"
    }
  }
  ```
- **Response Body**:
  ```json
  { "status": "ok" }
  ```
- **常见错误**：`missing_target_id`、`target_not_found`、`owner_mismatch`、`update_field_denied`、`invalid_dns_mode`、`invalid_args`、`dangerous_args_denied`、`invalid_env`、`dangerous_env_denied`、`invalid_routing`、`plugin_target_auto_launch_denied`、`permission_denied`、`target_changed`。

#### 3. 启动受管目标 `POST /api/plugin/v1/targets/launch`
- **高危操作**：首次触发将弹出系统原生审批弹窗（最长等待 30 秒）。HTTP 客户端 Timeout 必须设为 35~40 秒以上。
- **严禁启动期覆盖参数**：自有目标仅允许传 `targetId`（或 `id`），传入 `args`/`env`/`proxyNodeId` 等任何额外字段一律返回 `launch_field_denied`（借用目标仅允许传 `leaseId`，多余字段返回 `lease_field_denied`）。请先调用 `update` 保存配置再启动。
- **Request Body**:
  ```json
  {
    "targetId": "7c9e6679-7425-40de-944b-e07fc1f90ae7"
  }
  ```
- **Response Body (成功)**:
  ```json
  { "status": "ok" }
  ```
- **常见错误**:
  - `launch_field_denied`: 启动请求体携带了除 `targetId`/`id` 之外的字段。
  - `target_not_found`: 目标 ID 不存在。
  - `owner_mismatch`: 试图启动非本插件创建的目标。
  - `dangerous_args_denied` / `dangerous_env_denied` / `invalid_routing`: 存量目标配置包含被拦截的参数、环境变量或非法路由规则。
  - `user_denied`: 用户在弹出的原生审批框中拒绝了本次启动请求。
  - `approval_timeout`: 用户在 30 秒内未作答，审批超时撤销。
  - `rate_limited`: 当前插件已有 1 个在途审批请求。
  - `target_changed`: 在用户审批期间目标配置或节点凭据被并发修改。

#### 4. 停止受管目标 `POST /api/plugin/v1/targets/stop`
- **Request Body**:
  ```json
  { "targetId": "7c9e6679-7425-40de-944b-e07fc1f90ae7" }
  ```
- **Response Body**:
  ```json
  { "status": "ok" }
  ```

#### 5. 删除受管目标 `POST /api/plugin/v1/targets/remove`
- **说明**：停止该目标的所有正在运行的进程实例，并将其从监视列表中永久移除。
- **Request Body**:
  ```json
  { "targetId": "7c9e6679-7425-40de-944b-e07fc1f90ae7" }
  ```
- **Response Body**:
  ```json
  { "status": "ok" }
  ```

#### 6. 查询目标列表 `GET /api/plugin/v1/targets/list`
- **Response Body**:
  ```json
  {
    "status": "ok",
    "targets": [
      {
        "targetId": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
        "name": "自动化采集器",
        "status": "running",
        "pid": 14208,
        "dnsMode": "dot",
        "proxyNodeId": "direct",
        "args": "--port 8080 --silent",
        "env": { "APP_ENV": "production" }
      }
    ]
  }
  ```

#### 7. 借用宿主已有目标 `POST /api/plugin/v1/targets/borrow` & `/return`
- 插件若需临时托管用户已在 Ghost 中配置好的应用（而不重复创建目标），可额外声明 `ghost.target.borrow.v1` 权限并申请 `leaseId`。借用期间支持在安全黑名单内修改上游、DNS、路由规则、`args` 与 `env`，归还或用户收回时自动恢复原快照。完整接口、错误码与恢复语义请查阅 [`spec-target-borrowing.md`](spec-target-borrowing.md)。

---

### 3.2 上游节点管理 (Upstream API)

#### 1. 创建专用节点 `POST /api/plugin/v1/upstream/create`
- **高危操作**：首次触发需用户审批确认（等待 30 秒）。客户端超时需配置为 35 秒以上。
- **Request Body**:
  ```json
  {
    "name": "香港专线 01",
    "type": "socks5",
    "host": "103.21.244.12",
    "port": 10808,
    "username": "proxy_user",
    "password": "proxy_secret_password"
  }
  ```
- **Response Body**:
  ```json
  {
    "status": "ok",
    "nodeId": "node-8a1f2b3c-4d5e-6f7a-8b9c-0d1e2f3a4b5c",
    "owner": "io.github.yourname.my-plugin"
  }
  ```

#### 2. 读取节点列表 `GET /api/plugin/v1/upstream/list`
- **安全保障**：所有节点的密码字段在返回时强制掩码为 `"******"`，防止任何脚本窃取账密。
- **Response Body**:
  ```json
  {
    "status": "ok",
    "nodes": [
      {
        "id": "node-8a1f2b3c-4d5e-6f7a-8b9c-0d1e2f3a4b5c",
        "name": "香港专线 01",
        "type": "socks5",
        "host": "103.21.244.12",
        "port": 10808,
        "isOwner": true,
        "auth": {
          "username": "proxy_user",
          "password": "******"
        }
      }
    ]
  }
  ```

#### 3. 删除专用节点 `POST /api/plugin/v1/upstream/delete`
- **Request Body**:
  ```json
  { "nodeId": "node-8a1f2b3c-4d5e-6f7a-8b9c-0d1e2f3a4b5c" }
  ```
- **Response Body**:
  ```json
  { "status": "ok" }
  ```

---

### 3.3 代理出网隧道 (Egress API)

#### 建立代理隧道 `POST /api/plugin/v1/tunnel/connect`
- **适用场景**：插件需要经由用户的上游节点，对外网建立底层 TCP/UDP 连接。
- **机制原理**：Ghost 负责向上游节点握手认证，隧道打通后，通过 Windows `WSADuplicateSocketW` API 将已经连通的 socket 句柄直接投递复制到插件进程中！插件端只需调用 `WSASocketW` 收养（Adopt）该句柄，即可直接读写数据。**插件无需集成复杂的 SOCKS5/HTTP 客户端协议栈。**
- **重要限制 (`tunnel_unsupported`)**：**仅限独立编译的 Windows x64 原生可执行程序（`runtime.kind: "none"`，entry 为 `.exe`）使用！** 解释型语言（如 Python、Node.js）调用时服务端将直接返回 `tunnel_unsupported` 错误（因为解释器进程 PID 与插件代码镜像不匹配）。
- **高危操作**：首次触发需要用户人工审批（等待上限 30 秒）。客户端超时请设置 35 秒以上。
- **Request Body**:
  ```json
  {
    "nodeId": "node-8a1f2b3c-4d5e-6f7a-8b9c-0d1e2f3a4b5c",
    "proto": "tcp",
    "targetHost": "api.github.com",
    "targetPort": 443
  }
  ```
- **Response Body**:
  ```json
  {
    "status": "ok",
    "proto": "tcp",
    "protocolInfo": "AQAA...",
    "protocolInfoBytes": 628,
    "node": {
      "id": "node-8a1f2b3c-4d5e-6f7a-8b9c-0d1e2f3a4b5c",
      "name": "香港专线 01",
      "type": "socks5"
    }
  }
  ```

---

### 3.4 交互与监控 (UI / Log / Stats API)

#### 1. 弹出系统 Toast 通知 `POST /api/plugin/v1/ui/toast`
- **XSS 安全防线**：`title` 与 `message` 在宿主端均采用纯文本（`textContent`）安全转义渲染，禁止任何 HTML 或脚本注入。
- **Request Body**:
  ```json
  {
    "level": "info",
    "title": "任务完成",
    "message": "数据同步已顺利结束，共处理 1,024 条数据。"
  }
  ```

#### 2. 上报插件日志 `POST /api/plugin/v1/log/ingest`
- **Request Body**:
  ```json
  {
    "level": "info",
    "message": "Worker thread pool initialized successfully.",
    "fields": { "workers": 4 }
  }
  ```

#### 3. 查询受管进程状态概览 `GET /api/plugin/v1/stats/overview`
- **隐私保护**：返回数据中各进程组的 `env` 环境变量会被服务端强制剔除，防止敏感凭据泄漏。
- **Response Body**:
  ```json
  {
    "status": "ok",
    "groups": [
      {
        "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
        "alias": "自动化采集器",
        "running": true,
        "pids": [14208],
        "tcpConnections": 3,
        "bytesSent": 1048576,
        "bytesReceived": 5242880
      }
    ]
  }
  ```

#### 4. 获取节点延迟状态 `GET /api/plugin/v1/stats/latencies`
- **Response Body**:
  ```json
  {
    "status": "ok",
    "latencies": {
      "node-8a1f2b3c-4d5e-6f7a-8b9c-0d1e2f3a4b5c": 45,
      "direct": 5
    }
  }
  ```

---

### 3.5 实时事件流订阅 (Events Stream API)

- **接口路径**：`GET /api/plugin/v1/events/stream`（或兼容路径 `GET /events?after=<seq>`）
- **协议规范**：标准 Server-Sent Events (SSE)。请求头需携带 `Accept: text/event-stream` 与 `X-Ghost-Plugin-Token`。
- **断线续传**：支持通过 `Last-Event-ID: <seq>` 请求头或 URL 查询参数 `?after=<seq>` 从指定序号开始续传历史事件。
- **平面分级隔离机制**：
  - **控制平面 (Control Plane)**：声明 `ghost.events.v1` 默认仅可接收控制面事件（如节点切换、进程生命周期变化、Toast 通知等）。
  - **数据平面 (Data Plane)**：涉及敏感网络 I/O（如实时的 DNS 解析记录、外联 TCP 目标地址与端口）属于数据平面。**插件必须在清单中额外显式声明 `events.read.data` 细粒度权限**，否则流中将自动过滤并屏蔽一切数据面消息。

---

## 四、 支持的开发语言与 SDK 获取

Ghost Proxifier 的宿主通信基于标准系统管道（`stdin`/`stdout`）与 HTTP REST API，理论上支持任何能够运行于 Windows 平台的编程语言！

### 4.1 支持的开发语言推荐

1. **Python (`runtime.kind: "python"`)**
   - **推荐度**：★★★★★（生态极其丰富，开发与迭代最快）。
   - **运行要求**：系统需安装 Python 3.9 或更高版本。
   - **典型场景**：数据爬虫、自动化脚本、任务调度、数据分析。
2. **Node.js / JavaScript (`runtime.kind: "node"`)**
   - **推荐度**：★★★★☆（搭配前端 Web 技术栈极佳）。
   - **运行要求**：系统需安装 Node.js。
   - **典型场景**：带丰富可视化面板、事件查看器或实时 Web 仪表盘的插件。
3. **原生编译型语言：C++ / Rust / Go (`runtime.kind: "none"`)**
   - **推荐度**：★★★★★（**零环境依赖、极致性能**）。
   - **运行要求**：直接编译为单个 Windows x64 `.exe` 可执行文件。
   - **特权能力**：如果你的插件需要调用 `ghost.egress.v1` 收养底层 socket（`WSADuplicateSocketW`），**必须使用此类原生 x64 语言**！
4. **批处理 / Shell 脚本 (`.cmd` / `.bat`)**
   - 适用于简单的启动器或一次性执行任务。

### 4.2 公开 SDK 与可运行模板

工具、模板和本规范都在 [ghost-plugin-sdk](https://github.com/liliBestCoder/ghost-plugin-sdk)。[最小模板](../../examples/plugin-template/)实际包含在 SDK 中，用 `tools/create_plugin.py` 创建自己的项目；[Flow Guard](../../examples/flow-guard/)是可打包的 API 示例。完整命令见 [发布走查](publish-walkthrough.md)。

```powershell
git clone https://github.com/liliBestCoder/ghost-plugin-sdk.git
python ghost-plugin-sdk/tools/create_plugin.py my-plugin --id io.github.yourname.my-plugin
python ghost-plugin-sdk/tools/plugin/gpkg.py pack --src my-plugin --out dist --min-app-version 1.3.0
```

带界面的参考实现：[事件查看器](https://github.com/liliBestCoder/ghost-plugin-events-viewer)、[能力示例](https://github.com/liliBestCoder/ghost-plugin-showcase)。使用时核对其固定 SDK 版本和权限代际。

## 五、 打包、本地调试与官方发布上架

### 5.1 本地开发与调试流程（开发者模式）

在向官方提交审核之前，可在本地直接调试插件：
1. **打开 Ghost 开发者模式**：进入 Ghost Proxifier 主界面 ➔ `设置` ➔ `插件设置` ➔ 勾选开启**「插件开发者模式」**。
2. **本地快速打包**：
   使用 SDK 中的 `gpkg.py` 工具打包源码（注意：`--out` 必须指向源码目录之外；常规 v1 权限组需指定 `--min-app-version 1.2.2` 或更高，声明 `ghost.target.borrow.v1` 或 `ghost.secret_env.v1` 时必须指定 `--min-app-version 1.3.0` 或更高）：
   ```bash
   python <sdk_path>/tools/plugin/gpkg.py pack --src . --out ../dist --min-app-version 1.2.2
   # 若声明了 ghost.target.borrow.v1 或 ghost.secret_env.v1：
   python <sdk_path>/tools/plugin/gpkg.py pack --src . --out ../dist --min-app-version 1.3.0
   ```
3. **本地加载与测试**：
   在 Ghost 界面的「已安装插件」面板，点击**「从本地安装」**，选择刚才生成的 `../dist/<plugin_id>-<version>.gpkg`。
4. **验证权限与生命周期**：
   在界面中点击“启用”，观察原生权限弹窗、握手是否成功、UI 嵌入是否正常展示，以及停止时是否优雅退出。

### 5.2 官方审核与签名

统一通过官方开发者 QQ 群 **945138408** 提交 `.gpkg`、源码仓库与 Commit SHA、开发者公钥、双语元数据、图标、权限用途和复现步骤。GitHub issue 用于工具或文档问题反馈。

开发者自己签名 `ghost-plugin.json`；官方审核后对登记开发者公钥的 `registry.json` 进行离线根签名。审核不会要求开发者提交私钥。完整发布命令见 [发布走查](publish-walkthrough.md) §4～§6 和 [签名规范](spec-release.md)。

## 六、 可打包的 API 实战示例

[Flow Guard](../../examples/flow-guard/)包含 `manifest.json` 与完整 `main.py`，与官网展示代码一致。它请求 `ghost.stats.v1`、`ghost.ui.v1`、`ghost.log.v1`，演示握手、Token 内存持有、只读统计、通知、日志与 Windows 停止事件。

```powershell
python tools/plugin/gpkg.py pack --src examples/flow-guard --out flow-dist --min-app-version 1.3.0
```

外部插件统计只显示自身有权访问的资源。此示例不借用、不创建 Target，列表为空是预期结果。HTTP 401/403 会停止示例，429 会退避，不把凭据输出到错误信息。

## 七、 总结与最佳实践准则

1. **Token 永不落盘**：切忌将 `token` 输出至日志、写到本地临时文件或放入命令行参数。
2. **UI 严格跨源隔绝**：UI 页面如需访问 Ghost 数据，必须请求插件自己的 HTTP 服务由插件代调，严禁将 Token 传入 iframe。内置 Web 服务必须配置 `frame-ancestors`。
3. **fail-closed 永不回落直连**：网络代理隧道建立失败时，直接切断连接，绝对不可擅自回退为本地直连，以免造成真实环境下的真实 IP 泄露与网络污染事故。
4. **版本号规范**：提交官方审核前，务必在 `manifest.json` 中递增 `version`；常规 v1 权限组确保 `minAppVersion >= 1.2.2`，声明 `ghost.target.borrow.v1` 或 `ghost.secret_env.v1` 时确保 `minAppVersion >= 1.3.0`。
5. **官方审核渠道**：请统一前往 **Ghost Proxifier 官方开发者 QQ 群** 提交工单和 `.gpkg` 审核材料。


## Target 借用扩展

新增 `ghost.target.borrow.v1`，借用和归还使用独立权限；修改、启停继续使用 v1 接口，附带 `leaseId`。不传 `leaseId` 时原 owner 和权限行为不变。完整协议、允许字段和恢复规则见 [Target 借用](spec-target-borrowing.md)。
