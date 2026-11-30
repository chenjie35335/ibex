# 定位案例：证据获取与分析路线

当前尚无服务器实测结果，不能声称某个 bug 已达到 Top-1。本文件先给出 bug 0 的静态缺陷分析及运行后的验证路线；正式案例由导出脚本从三次均 Top-10 的实际结果中选择。

bug 0 将译码器 LB/LBU 路径的访存类型由 `2'b10` 改成 `2'b00`。其他分支显示 `2'b00` 用于 LW，因此它会把字节读误当成字读。真正错误位置是 `bug_info.json` 指定的 decoder 实例及第 327 行，而最终架构 mismatch 可能出现在更下游的 load 结果，不能以 mismatch 模块替代真实 bug。

1. **Failing test case reduction**：外层脚本保存原始 CoreMark ELF（案例包中的 `original_input.elf`），SBFL 的 `reduce/mod.rs` 执行 strip、NOP 未执行指令、去无关前缀和后缀。`is_same_failure_site` 要求仍 Crash 且最后 PC 一致，这是保留原失败位置的启发式，不能称为全局最小失败程序。比较原始 ELF、各阶段 ELF 与 `init_case`（原始执行状态/覆盖不额外采集），报告文件长度、指令/trace 差异、最后 mismatch PC 与 reducing_time。
2. **Mismatch-guided backward mutation**：`mutator/psbfl_mutator.rs` 对失败 trace 经 `first_dynamic_entries` 处理后取最后 w 个 PC，映射至 ELF 文件 offset 并识别 16/32 位指令。默认 n 个候选的 head_quad 权重从 n² 递减到 1；理想 n=5 时为 25、16、9、4、1，对应概率各自除以 55。实际案例必须用其真实 n 和 PC，不能假定总有 5 条。比较 init 与选中 passing ELF 的差异，说明哪条指令的修改改变触发条件。此时不应臆测所有被拒绝的中间 mutation。
3. **Passing test case selection**：`selection.rs` 计算原始 coverage/state distance 并分别按 passing 集合的百分位排名归一化，再以 α=0.5 合成 fail_distance，sort 后选最多 120 条；不足 120 时使用实际数量。`pass_selection_metrics.csv` 与 simulator 日志记录真实选择顺序、距离和 corpus ID，`testcase/rank_*` 保存最终证据。案例应至少列举一对相似 passing/failing 的状态与覆盖差异。
4. **Suspiciousness calculation**：`spectrum/matrix.rs` 用失败 `init_case.cover` 和 selected `rank_*.cover` 构成矩阵。选择一个映射到目标 block 的覆盖点，逐一统计 ef、ep、nf、np，计算 Ochiai=ef/√((ef+nf)(ef+ep))。例如只含一个 failing 时，若该点失败覆盖则 ef=1、nf=0，分数为 1/√(1+ep)；实际 ep 必须来自运行文件。
5. **Ranking**：`bugloc.rs` 按覆盖点分数降序，调用 point2block 映射，再按 (scope,bid) 去重并输出。`blocks.json` 给出 block 所在 RTL 行，`result.log` 给出分数与顺序。用 `find_bug_rank` 对齐真实修改行，处理同分平均排名和输出截断，再报告三次 rank。不能只展示最好的重复。

所有 Rust 路径均相对于 `dv/verilator/simple_system_sbfl/`。运行和导出命令见 [EXPERIMENTS.md](EXPERIMENTS.md)。回传 `paper-case` 目录后即可把上面的验证路线补成有实测 PC、距离、覆盖计数、CPU 和排名的论文实例。
