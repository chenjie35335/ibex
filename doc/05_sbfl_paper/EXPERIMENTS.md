# 无 LLM 论文实验运行说明

本文对应 `ASP_DAC27_csj.pdf` 的 Table II、RQ1、RQ2、RQ3。交付内容是可搬到服务器执行的脚本；不包含模拟或填造的实验结果。`tasks.md` 是本次任务依据，保留了用户对该文件的修改。

## 在服务器运行

推荐使用一键入口：先激活服务器已有的 Spike/Verilator/Rust 环境，在仓库根目录执行：

```bash
bash scripts/run_paper_experiments.sh --cpus 4 --jobs 2
```

它依次检查依赖、同步 Python 工具环境、在缺失时编译 CoreMark、执行 bug 0 的三次试跑、全量实验、严格汇总、绘图并导出案例。任一步失败立即停止，日志保存在 `logs/paper-driver/`，试跑保存在 `logs/paper-pilot/`，正式结果保存在 `logs/paper/`，案例在 `logs/paper-case/`。默认不传资源参数时采用至多 4 核、1 个并发 bug。可在 tmux 中运行以避免 SSH 断开。

`--pilot-only` 只试跑；`--skip-pilot` 跳过试跑；`--plan-only` 只写计划，不需要 simulator、uv 或 ELF；`--output /data/results/paper` 指定输出位置。已有完整案例目录会保留，导出新案例时请使用新的输出位置或先移走旧案例。没有三次均 Top-10 的案例时导出 bug 0 供诊断，并不将其标为成功定位。中断后可重用同一命令，但未完成 repeat 目录仍需按下文说明先移走。

从仓库根目录执行，沿用已经配置好的 simulator / Spike / Rust / Python 环境，先编译 `examples/sw/benchmarks/coremark/coremark.elf`。需要 `uv`、FuseSoC；绘图需要 matplotlib。源码及这些新脚本应一起复制。实验功能放在新增脚本中，SBFL Rust 子模块和原有 batch 工具的源码保持原样。

```bash
# 只生成命令和带源码、数据集哈希的实验清单，不启动构建
python3 scripts/paper_experiments.py plan --output logs/paper --cpus 4 --jobs 2
# 正式实验：与 plan 使用相同参数，约 30 配置 × 3 次 × 126 bugs
python3 scripts/paper_experiments.py run --output logs/paper --cpus 4 --jobs 2
# 重新汇总，无须 simulator；缺失或失败返回非零并保留明细
python3 scripts/paper_experiments.py aggregate --output logs/paper
python3 scripts/plot_paper_experiments.py --results logs/paper
# 自动选择一个三次均 Top-10 的 ProFL 案例，也可指定 --bug 0
python3 scripts/export_paper_case.py --results logs/paper --output logs/paper-case
```

建议先单独用 `--case 0 --group timing --output logs/paper-pilot` 执行 plan/run/aggregate，检查环境及中间数据。pilot 与全量输出隔离，绘图拒绝将 pilot 作为完整数据集。服务器不必与本机路径相同：脚本从自身位置解析仓库目录。不要将本机已生成的 plan 作为服务器运行清单；在服务器重新 plan。

默认仅使用可用 CPU 的四分之一，至多 4 核；`jobs` 默认 1，可显式设为 2。所有子进程继承 CPU affinity 上限；Cargo、Rayon、OpenMP、make 并行线程上限设为 1。实验配置及重复之间顺序执行，仅同一批次的 bug 可以并行。因此完整运行先完成 ProFL 和 ProFL-FTCR，再执行其他项，两种计时实验期间不会混入本脚本的其他实验。仓库级互斥锁阻止同时启动第二个实验入口；这不能约束共享服务器上其他用户的任务，宜选择空闲时段并保持两组资源设置一致。

可用 `--group timing/baseline/ablation/window/alpha/strategy` 分批运行（各用独立输出目录）。`baseline` 只调度 P-Wit，`ablation` 只调度 MGBM/PTCS，ProFL 与 FTCR 统一放在 timing，避免重复运行参考组。要直接得到所有对比表与图，推荐默认 `all`。分批数据可保留各原始 TSV，按 method 合并三次明细与汇总后再绘图；不能把不同协议的同名方法混合。

已完成批次用 `completed.json` 标识，再次同命令运行会跳过；源码、参数、数据集变化则拒绝复用。中途失败批次不会自动追加至旧日志，必须先将该 `repeat-N` 目录移出结果树，再重跑同一协议。这个机制避免一个重复实验混入多次尝试。结果目录保留精确命令、环境、源码哈希、git diff、run/build/simulator 日志、完整中间数据和 corpus。

## 实验定义

| 配置 | 参数或模式 |
|---|---|
| ProFL | psbfl；reduce-insts；sort；w=5；head_quad；α=0.5 |
| P-Wit | 现有 withw 后端；不加入 ProFL 的 FTCR；其余公共预算一致 |
| ProFL-MGBM | random 后端，保留 FTCR 与 passing selection |
| ProFL-FTCR | 仅关闭 reduce-insts |
| ProFL-PTCS | 仅将 selection 改为 random，top-pass 仍为 120 |
| 窗口敏感性 | w=1…12，其他参数固定 |
| 距离权重敏感性 | α=0,0.1,…,1，其他参数固定 |
| 采样敏感性 | tail_quad、tail_linear、uniform、head_linear、head_quad |

公共配置显式指定 max-iters=20、top-pass=120、timeout=180s、周期上限沿用底层默认 5,000,000、Ochiai、line+branch coverage。top-sus=50、tracker-window=20、reduce-cover=false 沿用现有实现。ProFL 的参考配置在三项敏感性分析中复用同一组三次运行，不额外运行默认点。论文图未给出全部横坐标采样点的列表，1…12 和 0.1 间隔是这里明确采用的网格，而不是宣称原始实验逐点复刻。

**实现与论文的已知差异**：Table II 将 Na 写为每轮 128 次；现有 `StdMutationalStage::new` 实际使用 LibAFL 0.15.4 的每轮随机 1…128 次（上限 128），脚本保留现有算法。结果中应按该实际预算描述，不能声称固定 20×128 次。若论文要求严格固定 128，需要另行修改 Rust stage 并重新运行全部方法。P-Wit 使用本仓库适配实现，并不是对原 Wit-HW 官方程序独立复现。随机数沿用当前纳秒时间初始化；三次是从原始 ELF 新启动的独立随机实验，不是复制结果或从旧 corpus 继续。

无 LLM 场景下不运行 ProFL-S&R：该消融删除 SBFL 后把覆盖 RTL 交给 LLM，没有无 LLM 的定位分数/排名。也不运行论文中的 LLM 敏感性分析。

## 输出及统计口径

每次重复的 `summary.tsv` 仍由原有汇总入口产生，原有列格式不变。新增文件：

- `three_repeat_details.tsv`：每 bug 三次 rank、严格 Top-1/5/10 及 MAR@10；
- `three_repeat_summary.tsv`：每方法的数量、完成数、严格 Top-k 和 MAR@10；
- `baseline_comparison.tsv`、`ablation_comparison.tsv`、`sampling_strategy_comparison.tsv`：对应论文表格；
- `cpu_times.tsv`：每方法/重复/bug 的 generation、analysis、reduction CPU 时间与定位总 CPU 时间；
- `sensitivity_window.pdf/png`、`sensitivity_alpha.pdf/png`：以三次平均 MAR@10 为纵轴的折线图；
- `profl_success_distribution.pdf/png`：按 RTL 模块分组的 Top-1/5/10 成功 bug 数量条形图，各组互斥，各柱相加等于总成功数。

严格 Top-k 为同一 bug 三次都成功且平均并列名次均 ≤k，不能分别数三次 Top-k 后求均值，也不能取最好一次。沿用已有 `find_bug_rank` 的并列平均名次、末尾截断组和全同分处理规则。MAR@10 没有被任务重新定义，此处为每 bug 三次 capped rank 的均值再对全体 bug 求均值；超 10 或缺失按 11。完整率另列，缺失一律不记 Top-k；任何失败或缺失会使 aggregate 返回非零，绘图拒绝不完整结果。完整运行中未定位到目标（over top-50）属于定位失败，不属于运行失败。

CPU 主口径为 `gen_time + sbfl_time`，二者在 Rust 中通过 CLOCK_PROCESS_CPUTIME_ID 计量。`gen_time` **已包含 reduction**，不能再加 `reducing_time`；构建、调度等待及 LLM 不计入。`localization_cpu_seconds` 为 generation 与 analysis 的 CPU 时间之和，直接使用 SBFL 已有输出，不修改其计时实现。对 FTCR 速度比较应先对同一 bug 的三次 CPU 求均值，再比较两组；长尾案例按 FTCR 的三次均值排序选择，不能凭单次最慢记录选例。

## 案例证据及回传

开启 save-reduce、save-intermediate、save-corpus：由外层脚本复制的原始 CoreMark ELF（`initial_input.elf`）、各 reduction 阶段 ELF、约简后失败 `init_case.*`、选中 passing `rank_*.elf/.cover/.state`、selection CSV、`blocks.json` 和 `result.log` 都保留。`export_paper_case.py` 复制同一 bug 的三次全部日志与补丁，输出排名证据及 SHA256 清单；请将导出的目录带回本机即可继续完成实测案例分析。

案例正文应按以下真实证据串联：原始失败的 mismatch PC → FTCR 各阶段及保留失败位置 → 约简后 trace 最后 w 个候选（实现先去重动态 PC），head_quad 权重 n²,…,1 → 选中 passing 的距离及相近覆盖/状态 → 某覆盖点 ef、ep、nf（Ochiai=ef/√((ef+nf)(ef+ep))) → 覆盖点映射至 block 并去重 → 目标 RTL 行对应 block 的最终名次和三次稳定性。完整尝试序列未记录，不能由最终 ELF 反推每一次被拒绝的 mutation。参见 `CASE_STUDY.md` 的源码导览。

## 本机验证记录

已用标准库测试三次交集、缺失重复、重复行拒绝和实验变体定义；全部 30 配置通过真实 batch CLI 的 dry-run（仅使用临时输入占位文件，不运行 simulator）。当前环境无 uv/FuseSoC/CoreMark ELF/matplotlib/pytest，因此没有声称完成真实定位或绘图渲染；SBFL 源码无需修改；服务器环境按任务假设准备。原测试集需在服务器执行：

```bash
python3 -m unittest discover -s scripts -p test_paper_experiments.py
uv run --project tools/ibex_sbfl_batch --all-groups --frozen pytest -q tools/ibex_sbfl_batch/tests tools/ibex_sbfl_common/tests
```

原始 ELF 在案例包中命名为 `original_input.elf`。原始执行状态与覆盖若 SBFL 本身未输出，则不额外采集，也不把它们当成已有证据；使用现有 mismatch 日志、reduction ELF 与约简后状态开展分析。
