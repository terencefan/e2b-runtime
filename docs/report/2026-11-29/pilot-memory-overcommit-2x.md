# 2026-11-29 Pilot 固定 4GiB 启动内存的两倍超售压测

> [!NOTE]
> 当前文档类型：调研报告

## 侦察结论

> 原生 Pilot 的完整 228 箱验收未通过。228 个 4GiB 实例及第 229 个的额度拒绝均通过；216 个实例完成各 2GiB 工作集校验，但最后 12 个加载时触及 8GiB 物理余量保护，未进入 30 分钟稳态。

第五轮使用降低运行时开销后的候选版本，仍在 2026-11-29 16:40:26 UTC 因 MemAvailable=8,178,616KiB（约 7.80GiB）中止。宿主 OOM kill 及 sandbox cgroup OOM kill 采样增量均为零。不能把空载箱数、额度限制或先前小规模验证当作本目标通过。

原 Pilot 已恢复 Ready：版本 `0.30.0+canary.main.ff1e749d7`、原大页池 233472 页（456GiB）、`maxSandboxes=200`。原 Nomad Job 保持 Stop=false 且关键配置与备份一致；原 API Service UID、端口保持一致。实验 VMM 为零，实验服务和两个恢复定时器均已停止。

### 可复现方法

在专用 `x86-e2b-pilot` 上使用 [原生压测程序](../../../experiments/pilot-memory-overcommit/stress/native/benchmark.py) 构建普通页固定 4096MiB 模板，经独立 E2B API 创建 228 个实例，并逐箱检查 API 规格、guest MemTotal 和空闲页报告参数。先验证第 229 个请求，再按 48、96、144、192、216、228 分档加载。每个 worker 对 2GiB 区域的每一个 4KiB 页写入按偏移可校验的数据，循环校验，全部就绪后才开始 1800 秒计时。

以 Firecracker PSS、宿主 MemAvailable、OOM 计数和 guest 新鲜状态交叉核实。完整通过后才执行 32 个存活实例释放 64GiB、物理回收至少 48GiB、重新写满的后续验收；本轮未到达这些步骤。脱敏完整回执以 gzip 归档，可用 `gzip -dc` 读取。

## 范围

仅操作原生 Pilot `10.140.52.191`，节点 ID `d9f88639-5b16-8260-a4ff-8881640acfe2`。MemTotal=528,189,256KiB，约 503.72GiB，255 个逻辑 CPU，宿主内核 `6.8.0-124-generic`。本轮用 456GiB 作为 sandbox 物理预算，允许完整声明 912GiB；228×4GiB 恰好用满两倍额度。

API、PostgreSQL、Redis、模板存储及本地镜像服务独立于 Production。测试期间原 Pilot 排空、Nomad 客户端暂停，原共享 builder 暂不能接新任务；原 Nomad Job 未停止或改写，共享 Production API、数据库和其余宿主机未切换此模式。原 456GiB 大页预留暂时释放，结束后恢复。

## 方法

### 固定的验收条件

| 条件 | 本轮设置 |
| --- | --- |
| 实例数 / 启动内存 | 228 / 每箱 4096MiB |
| 物理 sandbox 预算 / 声明上限 | 456GiB / 912GiB |
| 应用工作集 | 每箱实际写入并校验 2048MiB，总目标 456GiB |
| 稳态时长 | 全部工作集就绪后保持至少 1800 秒 |
| 额外请求 | 第 229 个应因 RAM 声明额度被拒绝 |
| 数量配额 | 节点 256、隔离租户 512，避免数量限额混淆结果 |
| 回收验收 | 32 箱释放 64GiB，要求宿主可用物理内存增加至少 48GiB，再写满 |
| 保护线 | MemAvailable 小于 8GiB 时冻结本次 VMM，并触发独立恢复 |
| 其他内存机制 | swap=0、KSM=0，Linux overcommit_memory 保持 0 |

先创建全部空载箱再加载工作集。这验证已创建实例增长时的整机密度，不代表已满载节点还能继续通过新实例的物理压力准入。

### 候选配置

`E2B_MEMORY_BACKING=ordinary`，`E2B_MEMORY_BUDGET_MIB=466944`，`E2B_MEMORY_PRESSURE_PERCENT=85`，`E2B_MEMORY_REPORT_FREE_PAGES=true`，`E2B_MEMORY_TRIM_GUEST_CACHE=true`，`E2B_MEMORY_DEMAND_ONLY=true`。仅 orchestrator 设置 `GOGC=10`、`GOMEMLIMIT=2GiB`，这是 GC 调节目标而非进程 RSS 硬上限；guest 和 API 未设置该限制。

普通页模式完整声明量包含放置中的请求，并复用节点放置锁。真实物理压力样本与 optimistic 声明计数分离。压力比例只约束新放置，不自动限制已运行实例未来增长。

空闲页报告使用容量为零的 balloon，不收缩 guest 可见 RAM。Linux 6.1 在驱动注册时会重写报告阶数；模板最终化在驱动就绪后严格写入并回读 order=0，并安装 envd.service 的 pre-start 配置。独立缓存键避免复用缺少该配置的旧快照。第五轮未运行外置缓存回收控制器，也未额外清理 guest 缓存或调整报告参数。

Demand-only 不执行内存预取、不保留可选访问 trace，dirty/removed 跟踪及按需读路径继续工作。普通页 NBD 暂存缓冲缩为 64KiB，大请求仍使用独立请求缓冲；legacy 大页连接保持 4MiB。源码 `e67dc6fa29b7b5de8ed5096165b5422ecdf691a0` 与二进制摘要记录在 [构建来源](pilot-memory-overcommit-evidence/native-density-runtime.json)。初始加载期间仅加强 guard/restore 对 comm=firecracker 的归属检查，保护阈值和工作负载不变；最终脚本摘要包含在回执中。

## 事实

### 最后一轮的分档结果

以下时间均为 2026-11-29 UTC；每档成功均表示该档所有 worker 完成 2GiB 写入且新鲜校验通过。PSS 是 VMM 合计驻留，不等于应用工作集。

| 时间 | 已完成工作集的箱数 | 应用数据 GiB | VMM PSS GiB | 宿主 MemAvailable GiB |
| --- | ---: | ---: | ---: | ---: |
| 16:01:48 | 48 | 96 | 111.344 | 377.246 |
| 16:11:52 | 96 | 192 | 210.695 | 277.410 |
| 16:22:07 | 144 | 288 | 309.536 | 178.106 |
| 16:32:32 | 192 | 384 | 408.385 | 78.656 |
| 16:38:04 | 216 | 432 | 457.849 | 28.800 |
| 16:40:26 | 最后 12 箱加载中止 | 未完成全量校验 | 未取得满载值 | 7.800，触发保护 |

216 个完整工作集已占 432GiB，VMM PSS 为 457.849GiB，相差约 25.85GiB；宿主其他占用及 MemAvailable 核算还需保留约 17.07GiB。剩余 28.8GiB 不足以同时容纳最后 24GiB 应用数据及 8GiB 保护余量。此判断有真实驻留测量支持，不是因 200 箱或租户数量配额中止。

228 个箱均已创建且通过启动检查，guest MemTotal 为 4,025,412KiB，报告参数为 0。第 229 个请求返回 HTTP503 / `sandbox_capacity_unavailable`。最后一次中止前进度采样显示 216 个已完成校验，另有实例正在写入；不能据此认定剩余实例已经具备完整工作集。

宿主 OOM kill 计数保持 0，sandbox cgroup 的 oom、oom_kill、high、max 采样均为 0。10 秒采样中的最小 MemAvailable 与 1 秒 guard 的触发值口径不同，触发点以 ABORT 回执为准。未开始满载 30 分钟计时，因此独立满载驻留审计、32 箱释放及再增长均没有执行。

### 历次原生试验边界

| 轮次 | 关键变化 | 结果 |
| --- | --- | --- |
| 第一轮 | 初始 ordinary 模式 | 216 箱完成，最后 12 箱加载时触发 8GiB 保护，failed |
| 第二轮 | 压缩可选预取追踪；额外执行 guest 缓存回收探针 | 216 箱完成后主动停止，incomplete |
| 第三轮 | 仅用 kernel cmdline 设置报告参数 | 首批 8 箱检测仍为 order 9，failed；已清理 |
| 第四轮 | 驱动注册后设置 order 0；尝试外置缓存回收 | 216 箱完成，余量不足，主动停止，incomplete |
| 第五轮 | demand-only、NBD 64KiB、较低 Go heap 目标；无外置回收器 | 216 箱完成，最后 12 箱加载时触发保护，failed |

所有失败或未完成回执均保留，没有用更低实例数、更小工作集或更低保护线替代原目标。第三轮之后的独立碎片探针释放交错 4KiB 页、保留 128MiB 数据持续校验，PSS 从 343,500KiB 降至 207,708KiB，证实驱动注册后 order 0 的回收机制有效；它不是整机密度通过证据。

### 先前机制验证

独立 12GiB 嵌套 KVM 中的 8GiB 预算、四个固定 4GiB guest、每箱 2GiB 数据、第五个请求拒绝、暂停恢复、运行中物理回收以及独立物理压力准入均已验证。运行中回收的宿主 MemAvailable 增加 1,182,356KiB，超过 1GiB。此处只有四箱、短时持续检查，不能替代 228 箱 30 分钟结果。

### 代码检查

API placement、nodemanager、orchestrator server、template server、Firecracker 和 memorybacking 相关检查通过。API orchestrator 全量测试使用隔离 PostgreSQL 18 / Redis fixture、`-parallel 4`，22.972 秒通过，fixture 已停止。block 包全量 race 检查通过；ordinary NBD 全量 race 检查通过，包含跨 64KiB 暂存缓冲的约 96KiB 和 4MiB 实际 wire 写入回读。Demand-only、报告初始化和 reclaim 相关测试通过。

普通页追踪压缩的顺序 2GiB 基准分配量由 100,762,680 字节降至 4,232,456 字节，随机、稀疏、重复和扩展访问类型的等价性已测。源码检查通过仅说明相应机制正确，不能抵消整机密度失败。

### 恢复核验

自动保护冻结并终止 228 个归属本次试验的 VMM。API 已同时停止，所以压测程序 finally 中的 228 次 DELETE 记录为 URLError，不能称为 API 清理成功；实际清理由独立恢复程序完成。网络清理回执记录清理 249 个 Pilot 空闲/实验槽位及 2061 条规则，剩余归属链接、namespace 均为零。

[最终恢复回执](pilot-memory-overcommit-evidence/native-final-recovery.json) 验证原 Pilot Ready、版本和 commit 不变、mTLS 校验通过、无证书及错误身份被拒绝、运行中 sandbox 为零、原任务配置保留。原 Job 唯一活动 allocation 为 running。原 Service UID 为 `efa38332-1cca-4df8-b274-b1e37fdecb03`，端口仍为 80→8080、5009→5009。实验防火墙表已删除。

[收尾回执](pilot-memory-overcommit-evidence/native-experiment-stopped.json) 验证所有实验服务和恢复定时器均不再运行。failed 状态保留本轮压力中止记录，不代表原 Nomad 客户端异常；原客户端 active。

## 排除项

- 未以低启动内存、稀疏虚拟地址、只读空页、swap、KSM 或 balloon 收缩模拟通过。
- 未将空载 228 箱、已完成的 216 箱或先前四箱验证计为完整目标通过。
- 未验证所有 guest 同时实际占满 4GiB；本目标只要求每箱 2GiB 应用数据，此外仍有 guest 内核等开销。
- 未执行 Production 升级、共享数据库迁移、旧模板跨 backing 恢复或全池容量发布。
- 本轮先创建再加载，不覆盖已负载节点的持续新建 SLA；85% 物理压力准入可能先拒绝新请求。

## 未确认项

完整 228×2GiB、30 分钟稳定性、全量 live balloon/swap 独立审计以及后续 32 箱释放再增长均未完成。不能据现有结果承诺该配置可稳定兑现此密度。

已确认额外驻留开销压缩了物理余量，但尚未完整拆解 guest 内核、宿主内核及运行时各自的最终峰值。较低 Go heap 目标会增加 GC 工作，demand-only 会影响冷页访问行为；本次没有给出吞吐或延迟 SLA，也未完成适合 Production 的完整参数选择。

## 建议

保留当前原版 Pilot 默认配置，候选保持 Draft。下一次继续 228 箱目标前，先量化并减少真实额外驻留开销，必须给最后一档和 8GiB 保护余量留出空间；现有第五轮仍不足。不要通过调低工作集、减少箱数或降低保护线把本轮改写为通过。

完成额外开销优化后，应重新执行同样的完整 228 箱、1800 秒和释放再增长验收。Production 推广还需单独版本化配置、部署回滚和真实业务验证，本报告不构成已发布结论。

## 参考资料

- [原生压测程序](../../../experiments/pilot-memory-overcommit/stress/native/benchmark.py)
- [工作集程序](../../../experiments/pilot-memory-overcommit/stress/native/worker.py)
- [物理驻留审计](../../../experiments/pilot-memory-overcommit/stress/native/audit-residency.py)
- [最后一轮摘要](pilot-memory-overcommit-evidence/native-density-summary.json)
- [最后一轮完整脱敏回执](pilot-memory-overcommit-evidence/native-demand-only-run.json.gz)
- [逐次进度采样](pilot-memory-overcommit-evidence/native-demand-only-progress.jsonl)
- [全部脱敏证据](pilot-memory-overcommit-evidence/)
- [候选 Draft PR #5](https://github.com/terencefan/e2b-runtime/pull/5)，叠加于 Draft PR #4
- [原可变内存方案](https://aicarrier.feishu.cn/wiki/BgFAwslHAiWQ2gkJxtkchfyenId)
- [Linux 6.1 page_reporting.c](https://raw.githubusercontent.com/torvalds/linux/v6.1/mm/page_reporting.c)
