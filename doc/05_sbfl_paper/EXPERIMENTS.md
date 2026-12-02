# 无 LLM 论文实验运行说明

本文对应 `ASP_DAC27_csj.pdf` 的 Table II、RQ1、RQ2、RQ3。交付内容是可搬到服务器执行的脚本；不包含模拟或填造的实验结果。`tasks.md` 是本次任务依据，保留了用户对该文件的修改。

## 在服务器运行（Docker）

宿主机需要 Linux x86_64、可用的 Docker Engine、Bash 和 Python 3；不再要求宿主机安装 Verilator、Spike、Rust 或 uv。将完整仓库及已初始化的 SBFL 子模块复制到服务器，包含新增的 `docker/paper/` 和 scripts 文件。不要仅复制已提交的旧版本。

在仓库根目录执行：

```bash
# 首次自动构建镜像，再运行试跑、全部实验、汇总、绘图、案例导出
bash scripts/run_paper_experiments.sh --cpus 4 --jobs 2
```

建议先只试跑：

```bash
bash scripts/run_paper_experiments.sh --cpus 4 --jobs 2 --pilot-only
# 试跑成功后启动全部实验；已完成的试跑会复用
bash scripts/run_paper_experiments.sh --cpus 4 --jobs 2
```

首次构建会从 Ubuntu、GitHub、PyPI 和 Rust 源下载依赖，之后复用镜像。构建阶段默认最多两个编译任务（单核机器为一个），用 `--build-jobs 1` 可进一步降低负载。`--cpus` 和 `--jobs` 控制实验容器，与镜像构建并行度分开。宿主机不必激活原先的实验环境。可在 tmux 中运行，避免 SSH 断开。

镜像由 [Dockerfile](../../docker/paper/Dockerfile) 定义：Ubuntu 22.04、**Verilator v5.038**（论文实现段落明确指定），Spike 使用 SBFL C++ 源码注明兼容的 `ibex-cosim-v0.3`，Rust 1.94.1，uv 0.9.13，cargo-make 0.37.24。RV32 GCC 使用仓库 `ci/vars.env` 的 lowRISC `20220210-1` 发行包。除 Verilator 和 Ubuntu 外，这些版本是本次容器的工程选择，不能声称论文指定了它们。[Verilator 官方版本](https://github.com/verilator/verilator/releases/tag/v5.038)与[安装说明](https://verilator.org/guide/latest/install.html)可供核对。镜像构建和实际实验启动都会检查 `verilator --version` 必须是 5.038。

默认镜像名为 `ibex-paper:verilator-5.038`。默认输出：

镜像包含 CoreMark 转换 VMEM 所需的 `srecord` 包（命令名为 `srec_cat`）。旧镜像若报找不到该命令，更新仓库后使用 `--rebuild-image` 重建；此依赖放在 Dockerfile 末尾，以复用已有工具链构建层。镜像 ID 变化后，使用新的 `--output` 目录，避免与旧实验清单冲突。

- `logs/paper-docker/`：正式结果、CPU 表格和图表；
- `logs/paper-docker-pilot/`：bug 0 的三次试跑；
- `logs/paper-docker-driver/`：实验流程日志；
- `logs/paper-docker-case/`：实际案例和中间证据；
- `logs/.paper-docker-cache/`：Cargo、uv、编译产物和临时工作目录。

结果文件使用宿主机当前用户的 UID/GID 创建，不需要 sudo。容器用 CPU affinity 限制所有后代进程；不使用 privileged 或挂载 Docker socket。宿主机的原生 target 构建目录被独立的 Docker 构建缓存覆盖，不混用编译产物。临时 bug 工程位于容器仓库外的 `/experiment-cache/tmp/`，满足现有 batch 工具的路径要求。

可选命令：

```bash
# 只构建/检查镜像，不启动定位
bash scripts/run_paper_experiments.sh --build-only --build-jobs 2
# 镜像已存在时重新构建
bash scripts/run_paper_experiments.sh --rebuild-image --pilot-only
# 指定宿主机结果位置
bash scripts/run_paper_experiments.sh --cpus 4 --jobs 2 --output /data/results/paper
# 在容器中只生成实验命令和清单，不运行定位（镜像缺失仍会先构建）
bash scripts/run_paper_experiments.sh --plan-only
```

`--skip-pilot` 可跳过试跑。指定 `--output /data/results/paper` 时，试跑/驱动日志/案例分别保存在同级的 `paper-pilot`、`paper-driver`、`paper-case`。容器把该宿主机父目录映射为 `/paper-output`，所以运行日志中的结果路径可能以 `/paper-output/` 开头；文件实际保存在指定的宿主机目录。

实验配置和重复之间顺序执行，仅同一批次的 bug 可以并行。完整运行先完成 ProFL 和 ProFL-FTCR，再执行其他项，两种计时实验期间不会混入本脚本的其他实验。仓库级互斥锁阻止同时运行第二组定位；共享机器上的其他任务不由该锁控制。

已完成批次用 `completed.json` 标识，再次使用相同命令会跳过。中断或失败后，须将报错的未完成 `repeat-N` 目录移出结果树再重跑，避免一个重复混入多个尝试。源码、参数、输入 ELF、Verilator 版本和 Docker 镜像 ID 都参与协议校验；镜像或配置变化时请使用新的输出目录。Docker 模式默认使用新的 `paper-docker` 目录，不混用此前原生运行的结果。

已有完整案例目录会保留；导出新案例时请先移走旧目录或使用新的输出位置。没有三次均 Top-10 的案例时导出 bug 0 供诊断，不将其标为成功定位。运行会自动完成 aggregate、绘图及导出；后处理脚本也可以读取回传的 TSV 和日志独立使用。

若在 `plan` 成功后紧接着执行 `run` 就报 `different plan`，旧脚本存在 cases 元组与 JSON 列表比较不一致的问题。更新 `scripts/paper_experiments.py` 即可，无须重建镜像；Docker 会直接读取挂载的脚本。修复后，只有 `plan.json` 且没有任何运行产物的目录可自动刷新清单；有运行产物时仍拒绝协议变化，并打印具体变化字段。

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

已用标准库测试三次交集、缺失重复、重复行拒绝和实验变体定义；全部 30 配置通过真实 batch CLI 的 dry-run（仅使用临时输入占位文件，不运行 simulator）。Docker 入口已通过模拟 daemon 的参数、路径、UID、CPU 和失败退出测试；30 种配置通过真实 batch CLI dry-run。按用户要求，本机不构建 Docker 镜像、不运行真实定位；镜像及 simulator 集成须在服务器通过 pilot 验证。SBFL 源码无需修改。协议及 Docker 入口测试可直接运行：

```bash
python3 -m unittest discover -s scripts -p 'test_paper*.py'
uv run --project tools/ibex_sbfl_batch --all-groups --frozen pytest -q tools/ibex_sbfl_batch/tests tools/ibex_sbfl_common/tests
```

原始 ELF 在案例包中命名为 `original_input.elf`。原始执行状态与覆盖若 SBFL 本身未输出，则不额外采集，也不把它们当成已有证据；使用现有 mismatch 日志、reduction ELF 与约简后状态开展分析。
