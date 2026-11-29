# 2026-11-29 Pilot 固定启动内存的两倍超售验证

> [!NOTE]
> 当前文档类型：调研报告

## 侦察结论

目标为 sandbox 启动即有 4 GiB，完整声明 RAM 总和最多为物理 sandbox 预算的两倍，假设平均使用率约 50%。这不同于 1 GiB 起步、按需增长到 4 GiB。小规模机制验证已在 x86-e2b-pilot 的独立 KVM 环境完成；随后按用户明确目标启动原生宿主机 228 箱压力验收，不修改共享 Production API 或数据库。

已验证普通页固定模板构建、4 个 4 GiB 实例并存、第 5 个请求容量拒绝、每箱 2 GiB 实际工作集、暂停恢复及运行中物理内存回收。真实物理压力准入、已有实例存活及释放压力后的恢复创建也已通过。

### 可复现方法

使用 [acceptance.py](../../../experiments/pilot-memory-overcommit/acceptance.py) 经真实 E2B API 构建固定 4096 MiB 模板，创建实例并读取 API 和 guest `/proc/meminfo`。每个实例随后写入 2 GiB 匿名数据，每 4 KiB 页保存可校验内容，循环校验并记录 guest 时间戳。通过 Firecracker PSS/RSS、可用物理 RAM、大页计数及 swap 交叉核验。使用独立 [pressure.py](../../../experiments/pilot-memory-overcommit/pressure.py) 验证实际驻留压力下的准入拒绝及释放后的恢复。

## 范围

### 已完成的小规模机制验证

试验在 x86-e2b-pilot 的嵌套 KVM VM 内，VM 物理内存 12 GiB，外层 cgroup MemoryMax 15 GiB、CPUQuota 400%，有有限运行时间。为 sandbox 声明准入定义 8 GiB 物理预算，另外留出 4 GiB 给 guest 宿主 OS、VMM 和缓存等开销。声明上限 16 GiB，四个 4 GiB VM，超过此嵌套 VM 的物理 RAM。

没有把宿主机 456 GiB 大页池改成普通页，没有改动 Production 入口、共享 PostgreSQL/Redis、现网模板或默认标签。现网 Pilot 共享 builder 的配置保持原样。试验复用先前独立 KVM 试点的磁盘和本地测试制品。

## 方法

API 和 orchestrator 仅在独立环境设置 `E2B_MEMORY_BACKING=ordinary`。builder 为该环境重建普通页模板，并在设置 `E2B_MEMORY_REPORT_FREE_PAGES=true` 时启用空闲页报告。API 用 `E2B_MEMORY_BUDGET_MIB=8192` 限制总声明量，包括已经成功和正在放置的实例。正在放置到完成的转移复用原有同一节点锁，防止重复漏算。

首次实际放置发现原有普通页逻辑在创建成功后将声明 RAM 暂时累加到 MemoryUsedBytes，第三个实例因暂计占用被拒绝。修复为另存最后实测驻留样本，普通页压力准入只读取该样本，完整声明计数继续累加。对应测试覆盖连续四次 optimistic add 后仍能按实测内存判断，第五次因声明上限拒绝。

物理压力独立于声明额度：最后实测 host used 达到总物理内存 75% 时拒绝新创建。该门禁不回收已运行实例，也不承诺已有实例同时增长到满额时仍能兑现全部内存。试验不启用 swap 或修改普通 Linux overcommit 开关来伪造容量。

## 事实

| 项目 | 已核实结果 |
| --- | --- |
| VM 物理内存 | MemTotal 12,248,260 KiB，配置 12 GiB |
| sandbox 物理预算 | 8 GiB |
| 完整声明上限 | 16 GiB，即 2 倍预算 |
| 启动规格 | 四个实例 API 均为 4096 MiB，guest MemTotal 均为 4,025,412 KiB |
| 超额请求 | 第五个 4 GiB 请求返回 HTTP 503 / sandbox_capacity_unavailable |
| backing | HugePages_Total=0，SwapTotal=0 |
| 源码 | [Draft PR #5](https://github.com/terencefan/e2b-runtime/pull/5)，叠加在可变内存候选 PR #4 上，尚非生产发布 |
| 单测 | placement、nodemanager、orchestrator server、template server 相关测试通过 |
| 扩展测试限制 | 补齐一次性本地 PostgreSQL 18 和 Redis fixture 后，`go test -parallel 4 ./packages/api/internal/orchestrator` 通过，耗时 22.972 秒。初始缺 fixture 及默认并发超过测试库连接上限的失败已解决。测试结束后两个本地 fixture 均停止 |

### 实际工作集结果

四个 sandbox 各写入并校验 2,147,483,648 字节，所有页按偏移写入校验内容。声明总额 16 GiB，预算 8 GiB，Firecracker 合计 PSS 8,807,444 KiB，VM MemAvailable 2,288,328 KiB。再维持 30 秒，全部进程继续校验且 guest 规格不变。

释放三箱后，剩余箱暂停恢复，API 与 guest 仍为约 4 GiB，同一进程 PID 1599 的工作集检查通过。释放该进程的数据但保持 sandbox 运行，PSS 从 1,374,552 KiB 降到 170,444 KiB，VM MemAvailable 从 10,066,396 KiB 增到 11,248,752 KiB。独立回读回执验证可用物理 RAM 增加 1,182,356 KiB，超过 1 GiB。此处的回收证明同时看物理可用 RAM，不能只看单个进程 RSS。

试验配置的 balloon 容量为零，只启用空闲页报告，不减少 guest 可见 RAM。KSM=0、SwapTotal=0、HugePages_Total=0，Linux overcommit_memory 保持 0。

### 压力准入结果

在仅有一个 4 GiB sandbox、远低于 16 GiB 声明上限时，用独立有界进程制造实际驻留压力。节点上报 used 为 10,627,883,008 字节，总物理 RAM 为 12,542,218,240 字节，约 84.7%。新建返回 HTTP 503 / sandbox_capacity_unavailable，已有箱仍可读取 guest 内存信息且保持 4096 MiB。终止压力进程后，新建恢复 HTTP 201，再次核对 API 和 guest 规格通过。

回执还确认新模板的 `balloon.reporting=true`、`hinting=false`。全部测试 sandbox 已销毁，结束后的节点 sandboxCount 和 allocatedMemoryBytes 均为零。密度和恢复阶段使用原候选 API，压力阶段切换到仅修正 ordinary 节点物理指标展示的 API，两阶段二进制摘要分别记录在 runtime-builds.json。

## 排除项

- 本次不是把 sandbox 启动内存降到 1 GiB。
- 本次没有用稀疏虚拟地址或只创建空闲实例替代 2 GiB 实际工作集验收。
- 本次不使用 swap、KSM 或传统 balloon 作为超售成立的前提。
- 小规模 8 GiB 预算试验不能当作整机 228 箱或全量 Production 容量验收。

## 未确认项

真实物理压力回执已归档。4 KiB 页首次写入触发 UFFD 的成本明显，四箱各写入并校验 2 GiB 从 13:09:34 到 13:13:40 UTC，约 246 秒。此结果来自 4 vCPU 的嵌套 KVM，不作为整机或 Production 性能承诺。

### 小规模验证收尾状态

试验 sandbox 均已销毁，独立数据库正常关闭，外层试验 VM 停止。试验磁盘和构建制品保留用于复现，不占用运行内存。现网 Pilot 复查为 Ready，版本仍为 0.30.0+canary.main.ff1e749d7，原有大页池 233472 页、额外大页额度 0、maxSandboxes=200。原有默认池未切换到此实验模式。

### 原生 228 箱压力验收进行中

最终目标固定为 228 个 sandbox，每箱启动 4096 MiB、实际写入并持续校验 2048 MiB，全部满载后保持 1800 秒。物理 sandbox 预算 456 GiB，声明额度 912 GiB。150 箱嵌套方案已废弃，其执行脚本已删除。

原生 Pilot 上原任务已排空，原 Nomad Job 保留，客户端暂时停止；释放原 233472 个大页，由独立普通页运行时承载测试。测试 API、PostgreSQL、Redis、模板存储和镜像均隔离，新增私有端口限制为 loopback。原共享 builder 暂时不可承接新任务。独立三小时恢复定时器已启用；物理可用内存低于 8 GiB 时冻结本次 VMM 并触发恢复。恢复必须重新核验原版本、原大页数量和健康状态，不能以定时器已设置代替恢复完成。

执行顺序为先创建 228 个空载箱并检查第 229 个拒绝，再按 48、96、144、192、216、228 箱逐级实际写入。空载数量不是最终通过证据。全部工作集就绪后才开始 30 分钟计时；随后保持 228 箱存活，释放 32 箱工作集验证物理内存归还，再重新写满。物理压力准入为 85%，实例数量上限 256，隔离租户数量配额 512，从而不让默认 200/100 数量限制混淆两倍内存额度。

首轮原生试验已归档为失败：228 个空载箱与第 229 个拒绝均通过，216 箱已完成各 2 GiB 校验，但最后 12 箱加载时物理可用 RAM 降至 8 GiB 以下，保护自动中止，宿主及 sandbox cgroup OOM kill 增量均为零。原大页池与 Nomad 客户端已恢复，但原版进程启动时仍需回收遗留网络槽位，不能把启动进程等同于恢复 Ready。随后补充专用 Pilot 空闲槽位清理，并在原任务停用且无 VMM 时批量移除实验规则及 E2B namespace 锚点。

堆采样中 PrefetchTracker.Add 占约 7.3 GiB，占采样 live Go heap 82%。新增只对 ordinary 4 KiB 模式生效的稀疏分块编码，保留页索引、首次访问顺序及访问类型；hugepage 模式保持原实现。2 GiB 顺序访问分配量由 100,762,680 字节降至 4,232,456 字节，追踪字本身 4 MiB。随机/稀疏/重复/扩展访问类型等价性及 block 全量 race 检查通过。候选正在同样的 228 箱、456 GiB 预算下重测，尚未确认最终通过。 第二轮在 144 箱档位进一步核实，每箱约 100 MiB 的文件缓存/slab 可回收。单箱执行 guest `sync` 和 `drop_caches` 返回约 65 MiB 空闲 RAM，2 GiB mmap 的校验及进程身份保持。随后本轮显式对全部 228 箱执行一次同样回收；这属于本轮配置，不能把结果描述为只靠元数据压缩，不能把清 cache 当成释放应用工作集。8 GiB 宿主保护线、456 GiB 预算及 2 GiB mmap 大小保持不变。生产侧自动缓存回收控制器尚未实现。执行源代码为 [native/benchmark.py](../../../experiments/pilot-memory-overcommit/stress/native/benchmark.py)。

第二轮随后主动停止，记录为 incomplete：全部 228 箱运行，216 箱已完成工作集，未开始最终稳态。所有 228 箱均经 API 删除成功。guest 参数最初为 order 9；单箱运行时写 0 后没有观察到预期 PSS 下降，因此不把运行时改参当作设备已采用 4 KiB 报告的证据。

第三轮使用源码 `ad16e4cec` 的新构建：在模板 kernel cmdline 设置 `page_reporting.page_reporting_order=0`，并启用 `E2B_MEMORY_TRIM_GUEST_CACHE=true` 复用有界 pre-pause sync/drop-caches，形成可复用的新模板。模板 server、Firecracker、memorybacking 全量相关测试已通过。压测程序新增逐箱核对报告参数为 0；本轮不执行额外运行时缓存清理或改参，仍需完成 228 箱和 30 分钟验证。

第三轮在首批 8 箱启动校验发现 order 仍为 9，程序立即失败并删除 8 箱。`/proc/cmdline` 确认参数已传递；[Linux 6.1 page_reporting.c](https://raw.githubusercontent.com/torvalds/linux/v6.1/mm/page_reporting.c) 的设备注册代码会重设全局报告阶数，因此只在 kernel cmdline 写 0 不够。

独立碎片回收探针先写满 256 MiB，再释放交错的 4 KiB 页，保留 128 MiB 持续校验。默认 order 9 下 VMM PSS 为 343,500 KiB；驱动初始化后设置 order 0 并等待后，PSS 降到 207,708 KiB，实归还 135,792 KiB，保留数据与进程校验通过。

源码 `be9d3b1a5` 修正为模板最终化期间通过 envd 严格设置并回读 order 0，失败拒绝构建；写入 envd.service 的 ExecStartPre 配置以覆盖后续冷启动。普通页报告模板单独轮换缓存键，避免取到未初始化的旧快照。第四轮据此重建模板并执行同一完整目标，目前尚未确认 228 箱稳态通过。

第四轮的 228 箱均通过 order 0 启动校验，216 箱完成工作集，但最后一档之前物理可用 RAM 约 26.5 GiB，不足以再写 24 GiB 并保留 8 GiB。短暂等待正常 GC 后仍不足。外置压力缓存回收器对 216 箱执行有界 sync/drop-caches，应用数据及 PID 均保持，但没有带来足够实际余量；本轮记录 incomplete，随后经 API 删除全部 228 箱。回收器还记录了 12 个尚无工作集文件的 HTTP404，不能当作应用数据错误。

第五轮降低宿主运行时开销而不降低应用工作集：`E2B_MEMORY_DEMAND_ONLY=true` 不预取且不保留可选访问 trace，dirty/removed 追踪与缺页读路径不变；ordinary NBD 暂存缓冲改为 64 KiB，大请求仍使用独立请求缓冲。真实 wire 测试覆盖跨缓冲的 96 KiB 和 4 MiB 写入及回读，ordinary 模式 NBD race 检查通过。宿主 orchestrator 设置 `GOGC=10`、`GOMEMLIMIT=2GiB`，外置缓存回收器停用。8 GiB 保护线、228 箱、456 GiB 预算及每箱 2 GiB 继续保持。所有旧测试箱清空后，独立自动恢复定时器重设为两小时；具体截止时间记录在本轮 scope。

## 建议

验收结果应分别报告声明额度比例、实际驻留量、物理余量和性能。全机放量时重新确定可用物理预算，保留 OS、VMM、缓存和突发余量，不能直接以全部 MemTotal 为 sandbox 预算。共享库、旧模板跨 backing 恢复及 Production 升级不由这次隔离试点自动覆盖。

## 参考资料

- [验收源代码](../../../experiments/pilot-memory-overcommit/acceptance.py)
- [压力验收源代码](../../../experiments/pilot-memory-overcommit/pressure.py)
- [原可变内存方案](https://aicarrier.feishu.cn/wiki/BgFAwslHAiWQ2gkJxtkchfyenId)
- [脱敏证据](pilot-memory-overcommit-evidence/)
- [源码 PR #5](https://github.com/terencefan/e2b-runtime/pull/5)
