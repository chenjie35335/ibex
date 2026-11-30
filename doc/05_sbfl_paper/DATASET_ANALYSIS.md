# 数据集生成与分布分析

## BluesFL 的变异生成机制

审阅本机相邻仓库 `../bluesfl_Ibex/src/bin/mutator.rs` 和 `scripts/ibex_boot.sh`。源码 SHA256 记录在 [dataset_counts.json](artifacts/dataset_counts.json)，便于服务器或后续版本核对。以下结论针对该实际版本，不能保证与最初生成数据时的版本完全一致；当前数据没有逐项保存 rule ID/随机种子，因此模板分布依据补丁内容审计。

生成器用 sv-parser 遍历 SystemVerilog AST，并由 BlockManager 组织模块实例 scope 与代码 block。可选的 coverage、波形及参数覆盖信息必须一起提供；提供时只对已覆盖位置提出修改，未提供时使用 plain coverage。遍历跳过 ANSI 端口声明。先收集每个 scope 的可修改 AST 节点及替换文本，再加权选 scope、随机选择一个候选，每个变体只应用一个候选替换。CSR scope 初始权重是其他 scope 的 1/26；失败反馈将 scope 权重减半。以“文件路径 + 修改位置”去重，最多尝试 50 次，force-oracle 模式要求修改位置有可映射的 block。由此数据集不是对 RTL 行或模块均匀抽样。

修改后复制工程，在隔离目录写入变异源码并调用 checker。`ibex_boot.sh` 构建变异 Ibex，用 CoreMark 和 Spike co-simulation 运行，只有输出含 `FAILURE: Co-simulation mismatch at time` 才以退出码 0 表示接受，构建失败或未检测到 mismatch 不保留。成功记录包括变异源码、统一 diff 和可选 oracle_info.json。论文报告 200 次注入得到 126 个可编译且可触发变体；当前仓库确实包含 126 个数字目录，但没有完整生成日志，不能独立重建另外 74 次失败的原因。

## 三种源码模板

| 模板 | 实际实现 | 数据集例子 | 对应处理器设计缺陷 |
|---|---|---|---|
| 运算符替换 | `+↔-`、`*↔/`、`&↔|`、`&&↔||`、`==↔!=`、`<↔>`、`<=↔>=`，只替换支持的 BinaryOperator | bug 1：`data_req_allowed & lsu_req_dec` → `data_req_allowed \| lsu_req_dec`，见 `verify_dataset/1/ibex_id_stage.sv.diff` | 访问许可与译码请求的联合条件被放宽，错误地产生 LSU 请求；模拟握手/使能布尔逻辑错误 |
| 常量修改 | 支持十进制及二/八/十六进制 literal；原值为 0 时改为 1，否则随机取 `[0,old)`，按表示宽度截断或填充，无法解析的值不变异 | bug 0：LB/LBU 的 `data_type_o = 2'b10` → `2'b00`，见 `verify_dataset/0/ibex_decoder.sv.diff` | 将字节访问误译成字访问；模拟译码控制编码、位宽、计数器边界或立即数常量写错 |
| 名称混淆 | 在 Expression 中随机选标识符，排除含大写字母的名称，从模块内候选按 Levenshtein 距离找最相近的不同名称，再对表达式文本整体 replace | bug 2：`div_sign_a ? alu_adder_i : op_a_i` → `div_sign_a ? alu_adder_i : op_b_i`，见 `verify_dataset/2/ibex_multdiv_fast.sv.diff` | 除法分子准备错误地使用另一操作数；模拟 a/b、q/d、输入/输出信号混淆和复制粘贴接线错误 |

这些修改在 RTL 层模拟设计者常见的控制、数据通路和编码缺陷，且保留的变体有程序可触发的架构差异，因此适合验证定位能力。但它们是单位置合成变异，不能据此宣称代表全部真实缺陷，尤其不能覆盖复杂多点交互、模拟电气/时序问题或实际项目缺陷发生频率。名字相似不保证类型、位宽或语义兼容，checker 的过滤也是数据分布的一部分。

## 对当前 126 个补丁的审计

可复现命令：

```bash
python3 scripts/paper_dataset.py --output doc/05_sbfl_paper/artifacts \
  --mutator ../bluesfl_Ibex/src/bin/mutator.rs
```

[mutation_audit.tsv](artifacts/mutation_audit.tsv) 保存每个 bug 的删除/新增文本、token 变化、模板及既有功能分类；[dataset_counts.json](artifacts/dataset_counts.json) 保存计数。空白、尾部空行不计为功能修改。分类说明的是补丁的可观察形态，并非生成日志里的实际 rule ID。

| 补丁形态 | 数量 | 比例 |
|---|---:|---:|
| 常量修改 | 54 | 42.86% |
| 运算符替换 | 39 | 30.95% |
| 标识符替换 | 27 | 21.43% |
| 复杂表达式/待核实 | 6 | 4.76% |
| 总计 | 126 | 100% |

6 个复杂修改是 36、51、61、84、131、147。例：51 插入地址表达式；84 出现 `mac_res[31:0][31:0]`；147 出现 `data_wdata_o[7:0][7:0]`。名称混淆实现对整个 Expression 文本做子串 replace，可能造成重复切片或重复条件，因此复杂文本不一定代表额外模板或人工修改。没有原始 rule 记录时保留“待核实”，不能硬算为第四种已知生成模板。

| 流水线主阶段 | 数量 | 比例 |
|---|---:|---:|
| ID/EX（含 ID/EX/WB 共用路径） | 41 | 32.54% |
| IF（含 IF→ID） | 37 | 29.37% |
| EX | 31 | 24.60% |
| LSU/MEM | 7 | 5.56% |
| WB | 6 | 4.76% |
| 退休/RVFI | 4 | 3.17% |

阶段归并与根目录 `bug_classification.md` 一致。13 个 RTL 模块的数量：fetch_fifo 18、decoder 16、id_stage 15、alu 13、multdiv_fast 13、prefetch_buffer 11、load_store_unit 7、if_stage 7、core 7、controller 7、wb_stage 5、ex_block 5、compressed_decoder 2。IF、ID/EX 和 EX 合计 109/126（86.51%），定位结果应考虑这一阶段偏重。

指令细分类及影响理由以 `verify_dataset/classification.tsv` 为依据，JSON 中给出主标签计数；`bug_classification.md` 的 ISA 汇总允许交叉，不能直接相加。RVFI 观测路径缺陷、通用流控缺陷也在集合中，不应强行标为一条 ISA 指令。

## 定位成功数量分布

`plot_paper_experiments.py` 读取真实的三次交集结果，以 RTL 模块为互斥分组画 Top-1/5/10 并列柱。三个 Top-k 是嵌套集合，不做堆叠。每个模块各 Top-k 柱高 ≤该模块 bug 总数，所有模块的柱高之和应与汇总表相同。尚未运行服务器定位，因此此处不附虚构的成功数量图；运行说明中的命令会自动生成 PDF 与 PNG。
