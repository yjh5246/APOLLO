# [NeurIPS 2025] Apollo Repair Framework

![Apollo Logo](assets/logo.png)

## Overview

The codebase implements the Apollo framework, which uses an agentic approach to repair Lean4 code. It supports whole-proof generation models and integrates with Lean compiler via Lean REPL. For a full description of the framework and detailed algorithms, see our paper [“APOLLO: Automated LLM and Lean Collaboration for Advanced Formal Reasoning”](https://openreview.net/forum?id=fxDCgOruk0) published at NeurIPS 2025.

![Apollo Pipeline](assets/pipeline.png)

## Evaluation Results

According to our evaluation results, Apollo improves the accuracy of modern theorem provers while sampling less proofs from the LLMs.

| Method                                    | Model Size | Sample Budget | Token Count    | miniF2F-test            |
| ----------------------------------------- | ---------- | ------------- | -------------- | ----------------------- |
| o3-mini                                   | -          | 32            | -              | 24.6%                   |
| o4-mini                                   | -          | 1             | -              | 7.0%                    |
| Goedel-Prover-SFT                         | 7B         | 25600         | 12.7M          | 64.7%                   |
| Kimina-Prover-Preview-Distill-7B          | 7B         | 1024          | 4.5M           | 70.8%                   |
| Goedel-V2-8B                              | 8B         | 32            | 168K           | 83.3%                   |
| o3-mini + Apollo                          | -          | 8             | -              | 40.2% (+36.9%)          |
| o4-mini + Apollo                          | -          | 15            | -              | 46.7% (39.7%)           |
| Goedel-SFT + Apollo                       | 7B         | 362           | 179K           | 65.6% (+0.9%)           |
| Kimina-Prover-Preview-Distill-7B + Apollo | 7B         | 307           | 1.3M           | 75.0% (+4.2%)           |
| Goedel-V2-8B + Apollo                     | 8B         | **63**  | **403K** | **84.9% (+1.6%)** |

## Requirements

- Supported platform: Linux
- Python 3.10
- The recommended Lean version is 4.17.0 (supplied with this codebase).

## Installation

1. **Install Lean 4**

   Follow the instructions on the [Lean 4 installation page](https://leanprover.github.io/lean4/doc/quickstart.html) to set up Lean 4.
2. **Clone the repository**

```sh
git clone --recurse-submodules git@github.com:aziksh-ospanov/APOLLO.git
cd APOLLO
```

3. **Install dependencies**

```sh
pip install -r requirements.txt
```

4. **Build Mathlib4**

```sh
cd repl
lake build
```

## Usage

You can use the Apollo repair as follows:

```python
import os
from apollo import ApolloRepair

code = '''
import Mathlib
import Aesop

set_option maxHeartbeats 0

open BigOperators Real Nat Topology Rat

theorem mathd_algebra_141 (a b : ℝ) (h₁ : a * b = 180) (h₂ : 2 * (a + b) = 54) :
    a ^ 2 + b ^ 2 = 369 := by
  have h3 : a + b = 27 := by
    field_simp [h₂]
  have h4 : (a + b) ^ 2 = 729 := by
    rw [h3]
    norm_num
  have expand : a ^ 2 + b ^ 2 = (a + b) ^ 2 - 2 * a * b := by
    ring
  have step1 : a ^ 2 + b ^ 2 = 729 - 2 * a * b := by
    rw [expand, h4]
  have step2 : 729 - 2 * a * b = 729 - 360 := by
    rw [h₁]
  have step3 : 729 - 360 = 369 := by
    norm_num
  exact step1.trans (step2.trans step3)
'''


# Parameters
max_attempts = 2 # maximum recursion depth
config = 'configs/baseline_sampling_kimina_prover.py' # config file for LLM
problem_dir = 'logs/test' # where to save final lean file and intermediate proof states

# Instantiate the Apollo repair object
manager = ApolloRepair(
    code=code,
    lemma_name='test',
    config=config,
    rec_depth=max_attempts,
    log_dir = problem_dir
)

# Run the entire fix/verify pipeline and get the final assembled proof path
final_proof_path = manager.run()

with open(final_proof_path, 'r') as f:
    proof = f.read()
print(proof)

'''
Final output should look like this:

import Mathlib
import Aesop
set_option maxHeartbeats 0
open BigOperators Real Nat Topology Rat
set_option pp.instanceTypes true
set_option pp.numericTypes true
set_option pp.coercions.types true
set_option pp.letVarTypes true
set_option pp.structureInstanceTypes true
set_option pp.instanceTypes true
set_option pp.mvars.withType true
set_option pp.coercions true
set_option pp.funBinderTypes true
set_option pp.piBinderTypes true
theorem mathd_algebra_141 (a b : ℝ) (h₁ : a * b = 180) (h₂ : 2 * (a + b) = 54) :
    a ^ 2 + b ^ 2 = 369 := by
    have h3 : a + b = 27 := by
        linarith
    have h4 : (a + b) ^ 2 = 729 := by
        rw [h3]
        norm_num
    have expand : a ^ 2 + b ^ 2 = (a + b) ^ 2 - 2 * a * b := by
        ring
    have step1 : a ^ 2 + b ^ 2 = 729 - 2 * a * b := by
        rw [expand, h4]
    have step2 : 729 - 2 * a * b = 729 - 360 := by
        linarith
    have step3 : 729 - 360 = 369 := by
        norm_num
    linarith
'''
```

We save the repaired theorem as a Lean file. Refer to config file to change the base LLM.

## Evaluation Datasets

We provide the evaluation datasets as JSONL files in the datasets directory. Each entry includes an `informal_statement` for the natural-language problem description and a `formal_statement` for the corresponding Lean4 formulation.

## Troubleshooting REPL

### General Troubleshooting

On rare occasions, the built REPL may stop compiling proofs, for example, after GPU cluster changes or a system reboot. To test whether REPL works, we supply `test_repl.py` script.

If REPL is set up correctly, you should see following message:

```python
{'sorries': [{'proofState': 0, 'pos': {'line': 16, 'column': 2}, 'goal': 'x y z w : ℕ\nht : 1 < x ∧ 1 < y ∧ 1 < z\nhw : 0 < w\nh0 : logb ↑x ↑w = 24\nh1 : logb ↑y ↑w = 40\nh2 : logb (↑x * ↑y * ↑z) ↑w = 12\n⊢ logb ↑z ↑w = 60', 'endPos': {'line': 16, 'column': 7}}], 'tactics': [],
 'errors': [], 'warnings': [{'severity': 'warning', 'pos': {'line': 8, 'column': 8}, 'endPos': {'line': 8, 'column': 24}, 'data': "declaration uses 'sorry'"}],
'infos': [], 'system_messages': '', 'system_errors': None, 'ast': {},
'verified_code': 'import Mathlib\nimport Aesop\n\nset_option maxHeartbeats 0\n\nopen BigOperators Real Nat Topology Rat\n\ntheorem aime_1983_p1_alt\n  (x y z w : ℕ)\n  (ht : 1 < x ∧ 1 < y ∧ 1 < z)\n  (hw : 0 < w)\n  (h0 : Real.logb x w = 24)\n  (h1 : Real.logb y w = 40)\n  (h2 : Real.logb (x * y * z) w = 12) :\n  Real.logb z w = 60 := by\n  sorry\n',
'pass': True, 'complete': False, 'verify_time': 11.440606832504272}
```

本地电脑真实运行时间

```python
{'sorries': [{'proofState': 0, 'pos': {'line': 16, 'column': 2}, 'goal': 'x y z w : ℕ\nht : 1 < x ∧ 1 < y ∧ 1 < z\nhw : 0 < w\nh0 : logb ↑x ↑w = 24\nh1 : logb ↑y ↑w = 40\nh2 : logb (↑x * ↑y * ↑z) ↑w = 12\n⊢ logb ↑z ↑w = 60', 'endPos': {'line': 16, 'column': 7}}], 'tactics': [], 
'errors': [], 'warnings': [{'severity': 'warning', 'pos': {'line': 8, 'column': 8}, 'endPos': {'line': 8, 'column': 12}, 'data': "declaration uses 'sorry'"}], 
'infos': [], 'system_messages': '', 'system_errors': None, 'ast': {}, 
'verified_code': 'import Mathlib\nimport Aesop\n\nset_option maxHeartbeats 0\n\nopen BigOperators Real Nat Topology Rat\n\ntheorem test\n  (x y z w : ℕ)\n  (ht : 1 < x ∧ 1 < y ∧ 1 < z)\n  (hw : 0 < w)\n  (h0 : Real.logb x w = 24)\n  (h1 : Real.logb y w = 40)\n  (h2 : Real.logb (x * y * z) w = 12) :\n  Real.logb z w = 60 := by\n  sorry\n', 
'pass': True, 'complete': False, 'verify_time': 46.69049549102783}
```

REPL should output `True` in the `pass` cell. If `pass` is False or is missing from the output, it means that REPL is not running. Usually, rebuilding the REPL resolves the issue; however, if it does not, follow these steps:

```sh
cd repl
lake clean
lake update
lake build
```

Cleaning and updating the Lean REPL typically fixes all problems. This repository is configured for Lean 4.17.0. To update the REPL version, please refer to the [Lean REPL repository](https://github.com/leanprover-community/repl).

### Missing Mathlib Namespaces in REPL

If running the REPL with:

```bash
cat temp.json | lean exe repl
```

does not allow opening namespaces such as `BigOperators` or `Real` after importing `Mathlib`, you may need to ensure that the Mathlib cache is downloaded and built before starting the REPL.

Run the following inside the REPL directory:

```bash
lake exe cache get
lake build Mathlib
```

This should resolve issues where `ApolloRepair` or namespace imports do not behave as expected. This applies both to local installations (e.g., VS Code + Lake) and cloud installations using `elan`.

## Bibtex Citation

```bibtex
@inproceedings{
   ospanov2025apollo,
   title={{APOLLO}: Automated {LLM} and Lean Collaboration for Advanced Formal Reasoning},
   author={Azim Ospanov and Farzan Farnia and Roozbeh Yousefzadeh},
   booktitle={The Thirty-ninth Annual Conference on Neural Information Processing Systems},
   year={2025},
   url={https://openreview.net/forum?id=fxDCgOruk0}
}
```

## Python 模块说明

仓库中的 Python 源文件均包含模块级说明；主要类和入口函数也补充了用途说明。

### 核心流程与配置

| 路径                                           | 功能                                                                                                |
| ---------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| `apollo.py`                                  | `ApolloRepair` 的端到端入口：预处理 Lean 代码、修复证明、提取并递归求解子引理，最后组装证明文件。 |
| `configs/baseline_sampling_goedel.py`        | Goedel-Prover-SFT 的模型、采样、搜索并发和 Lean 验证器配置。                                        |
| `configs/baseline_sampling_goedel_v2.py`     | Goedel-Prover-V2-8B 的模型、采样、搜索并发和 Lean 验证器配置。                                      |
| `configs/baseline_sampling_kimina_prover.py` | Kimina-Prover 的模型、采样、搜索并发和 Lean 验证器配置。                                            |
| `test_repl.py`                               | 提交示例 Lean 定理并打印验证结果，用于确认 REPL 是否正常工作。                                      |

### `prover/`：证明生成与验证

- `launch.py`、`launch_ols.py`：从命令行启动证明搜索，初始化数据、模型生成器、Lean 验证器和工作进程。
- `launch_solver.py`：为 Apollo 流程加载输入数据并启动 LLM 采样与 Lean 校验。
- `launch_hint_fixer.py`：批量执行提示驱动的证明修复，并记录修复结果。
- `utils.py`：提供模型提示模板、模型输出解析、配置与 JSONL 加载、时间戳及异步阶段任务工具。
- `algorithms/base.py`、`algorithms/sampling.py`：定义采样算法公共行为及多候选证明采样实现；`algorithms/__init__.py` 导出算法。
- `lean/verifier.py`：调用 Lean REPL 验证代码，并提供并行验证进程和调度器。
- `lean/ast_parser.py`：解析 REPL 返回的 Lean AST，提取声明、证明和源码位置信息。
- `lean/proof.py`：表示待验证证明、读取验证结果，并按 tactic 状态切分证明。
- `lean/__init__.py`：Lean 解析、证明和验证组件的包入口。
- `workers/data_loader.py`：加载问题数据、跳过已完成任务，并按节点分配工作。
- `workers/generator.py`：运行 vLLM 生成进程，将候选证明结果返回给调度器。
- `workers/search.py`：协调证明采样、Lean 验证以及成功/失败结果记录。
- `workers/batch_hint_fix.py`：运行批量提示修复工作进程。
- `workers/scheduler.py`：提供进程间队列、请求状态管理和统一调度接口。
- `workers/__init__.py`：集中导出数据加载器、调度器和工作进程。

### `utils/`：Lean 证明处理

- `syntax_repair.py`：修正常见生成格式问题，包括 `by`、`rw`、注释和缩进。
- `sorrify.py`：将 Lean 代码解析为证明树，定位无效片段并用 `sorry` 替换。
- `hint_repair.py`：读取 Lean 提示并尝试用建议 tactic 或通用 tactic 修复证明。
- `extract_lemmas_from_sorry.py`：从未完成目标中提取 proof state，生成可独立求解的子引理。
- `convert_lean_to_json.py`：拆分 Lean theorem/lemma，并转换为模型使用的 JSON 数据记录。
- `proof_assembler.py`：根据运行日志递归展开子证明并组装最终 Lean 文件。

### `repl/`：Lean 4 JSON REPL 子模块

`repl/` 是由 `.gitmodules` 管理的 Lean REPL 子模块，项目通过 `lake exe repl` 启动它。REPL 从标准输入读取以空行分隔的 JSON 请求，并向标准输出返回 JSON 结果。Apollo 的 `prover/lean/verifier.py` 调用该程序来编译和验证 Lean 代码，再使用返回的错误位置、未完成目标、tactic 信息和 AST 进行证明修复。

REPL 支持几种请求：

- **命令模式**：执行 Lean 声明，可新建环境或通过 `env` 标识继续使用已有环境；返回环境标识、错误/警告消息和 `sorry` 目标。
- **文件模式**：读取并处理一个 Lean 源文件，可选择返回所有 tactic 信息。
- **tactic 模式**：使用命令响应中的 `proofState` 标识继续执行 tactic，并返回更新后的目标状态。
- **快照序列化**：将环境或证明状态保存为 `.olean`，之后再恢复使用。

Lean 源码按职责分层：`REPL/Main.lean` 实现请求解析、状态管理、命令分派和主循环；`REPL/Frontend.lean` 调用 Lean 前端并保留 elaboration 信息树；`REPL/JSON.lean` 定义 JSON 请求/响应结构；`REPL/Snapshots.lean` 保存、恢复命令环境和 tactic 证明状态；`REPL/Lean/` 提供上下文表达式打印、环境序列化以及信息树筛选和导出；`REPL/Util/` 提供编译期搜索路径和通用对象序列化支持。

`repl/test/` 包含 REPL 功能测试：`.in` 是输入请求，`.expected.out` 是对应的标准输出；配对的 `.lean` 文件用于 Lean 编译或 Mathlib 测试。根级测试脚本构建 REPL 并运行用例，`test/Mathlib/` 下的脚本还会构建 Mathlib 并验证相应集成测试。

## 项目文件结构

```text
APOLLO/                                      # LLM 与 Lean 协作的定理证明修复项目
├── .gitmodules                              # 声明 Lean REPL 子模块的来源路径
├── LICENSE                                  # 项目许可证
├── README.md                                # 安装、使用、评测和模块文档
├── requirements.txt                         # Python 依赖列表
├── apollo.py                                # ApolloRepair 端到端修复与证明组装流程
├── test_repl.py                             # REPL 连通性与 Lean 验证示例
├── assets/                                  # README 使用的项目图片资源
│   ├── apollo_logo.png                      # Apollo 标志图
│   ├── logo.png                              # 项目 Logo
│   └── pipeline.png                         # Apollo 工作流程图
├── configs/                                 # 模型、采样和验证器配置
│   ├── baseline_sampling_goedel.py          # Goedel-Prover-SFT 基线配置
│   ├── baseline_sampling_goedel_v2.py       # Goedel-Prover-V2 基线配置
│   └── baseline_sampling_kimina_prover.py   # Kimina-Prover 基线配置
├── prover/                                  # 证明生成、搜索及 Lean 验证实现
│   ├── launch.py                            # 通用证明搜索命令行入口
│   ├── launch_hint_fixer.py                 # 批量提示修复入口
│   ├── launch_ols.py                        # OLS 证明搜索命令行入口
│   ├── launch_solver.py                     # Apollo 调用的 LLM 采样与验证启动器
│   ├── utils.py                             # 提示模板、配置加载和公共工具
│   ├── algorithms/                          # 候选证明生成算法
│   │   ├── __init__.py                      # 采样算法导出
│   │   ├── base.py                          # 采样算法公共基类
│   │   └── sampling.py                      # 多候选随机采样实现
│   ├── lean/                                # Lean 交互、解析与证明状态模型
│   │   ├── __init__.py                      # Lean 子模块入口
│   │   ├── ast_parser.py                    # REPL AST 与源码区间解析
│   │   ├── proof.py                         # 证明文本和 tactic 状态表示
│   │   └── verifier.py                      # REPL 验证函数及并行验证调度器
│   └── workers/                             # 并行搜索工作进程及其基础设施
│       ├── __init__.py                      # 工作进程和调度器导出
│       ├── batch_hint_fix.py                # 批量 Lean 提示修复进程
│       ├── data_loader.py                   # JSONL 问题加载与分布式分配
│       ├── generator.py                     # vLLM 模型生成进程
│       ├── scheduler.py                     # 进程间任务队列和请求调度
│       └── search.py                        # 采样、验证和结果记录进程
├── repl/                                    # Lean 4 JSON REPL 子模块
│   ├── .gitignore                           # REPL 子模块的忽略规则
│   ├── lake-manifest.json                   # Lake 依赖锁定清单
│   ├── lakefile.toml                        # Lean 库、repl 可执行文件及 Mathlib 依赖配置
│   ├── lean-toolchain                       # 指定 Lean 4.17.0 工具链
│   ├── README.md                            # REPL JSON 协议、模式和运行示例
│   ├── REPL.lean                            # 汇总导入 REPL 库模块
│   ├── test.sh                              # 构建 REPL 并运行基础及 Mathlib 测试
│   ├── .github/
│   │   └── workflows/
│   │       └── ci.yml                       # REPL 的 GitHub Actions 持续集成配置
│   ├── .vscode/
│   │   ├── copyright.code-snippets          # Lean 文件版权声明代码片段
│   │   ├── extensions.json                  # 推荐的 VS Code 扩展
│   │   ├── module-docstring.code-snippets   # Lean 模块文档注释代码片段
│   │   └── settings.json                    # REPL 子项目的 VS Code 设置
│   ├── REPL/
│   │   ├── Frontend.lean                    # 调用 Lean 前端并收集 elaboration 信息树
│   │   ├── JSON.lean                        # JSON 请求、响应及 Lean 消息数据类型
│   │   ├── Main.lean                        # JSON 输入循环、状态管理和命令分派
│   │   ├── Snapshots.lean                   # 命令环境与证明状态快照及序列化
│   │   ├── Lean/
│   │   │   ├── ContextInfo.lean             # 在上下文中格式化打印 Lean 表达式
│   │   │   ├── Environment.lean             # Lean Environment 的序列化和恢复
│   │   │   ├── InfoTree.lean                # 信息树筛选、sorry/tactic 查找及状态提取
│   │   │   └── InfoTree/
│   │   │       └── ToJson.lean              # 将 elaboration 信息树导出为 JSON
│   │   └── Util/
│   │       ├── Path.lean                    # 编译期 Lean 搜索路径读取器
│   │       └── Pickle.lean                  # 通用对象磁盘序列化和反序列化
│   └── test/                                # REPL 协议和 Lean/Mathlib 集成测试
│       ├── all_tactics.in                   # 请求提取所有 tactic 信息
│       ├── all_tactics.expected.out         # 所有 tactic 信息的期望响应
│       ├── by_cases.in                      # by_cases 分支处理输入
│       ├── by_cases.expected.out            # by_cases 分支处理期望响应
│       ├── by_cases.lean                    # by_cases Lean 编译测试
│       ├── calc.in                          # calc 证明输入
│       ├── calc.expected.out                # calc 证明期望响应
│       ├── def_eval.in                      # 定义求值输入
│       ├── def_eval.expected.out            # 定义求值期望响应
│       ├── dup_msg.in                       # 重复消息处理输入
│       ├── dup_msg.expected.out             # 重复消息处理期望响应
│       ├── dup_sorries.in                   # 重复 sorry 目标处理输入
│       ├── dup_sorries.expected.out         # 重复 sorry 目标期望响应
│       ├── enableInitializersExecution.in   # 初始化器执行选项测试输入
│       ├── enableInitializersExecution.expected.out # 初始化器执行选项期望响应
│       ├── file.in                          # 文件模式测试输入
│       ├── file.expected.out                # 文件模式期望响应
│       ├── file.lean                        # 文件模式读取的 Lean 示例
│       ├── have_by_sorry.in                 # have 声明中 sorry 的测试输入
│       ├── have_by_sorry.expected.out       # have 中 sorry 的期望响应
│       ├── import_lean.in                   # import 命令测试输入
│       ├── incomplete.in                    # 不完整输入处理测试
│       ├── incomplete.expected.out          # 不完整输入期望响应
│       ├── incomplete.lean                  # 不完整证明 Lean 编译测试
│       ├── infotree.in                      # elaboration 信息树测试输入
│       ├── infotree.expected.out            # 信息树导出期望响应
│       ├── invalid_tactic.in                # 无效 tactic 错误测试输入
│       ├── invalid_tactic.expected.out      # 无效 tactic 期望错误响应
│       ├── name_generator.in                # 名称生成器状态测试输入
│       ├── name_generator.expected.out      # 名称生成器期望响应
│       ├── no_goal_sorry.in                 # 无目标时 sorry 的测试输入
│       ├── no_goal_sorry.expected.out       # 无目标 sorry 的期望响应
│       ├── no_goal_sorry_2.in               # 无目标 sorry 的补充测试输入
│       ├── no_goal_sorry_2.expected.out     # 补充用例的期望响应
│       ├── options.in                       # Lean 选项处理测试输入
│       ├── options.expected.out             # Lean 选项期望响应
│       ├── pickle_environment.in            # 环境序列化测试输入
│       ├── pickle_environment.expected.out  # 环境序列化期望响应
│       ├── pickle_environment_with_imports.in # 带导入环境序列化测试输入
│       ├── pickle_environment_with_imports.expected.out # 带导入序列化期望响应
│       ├── pickle_open.in                   # open 命名空间环境序列化输入
│       ├── pickle_open.expected.out         # open 命名空间序列化期望响应
│       ├── pickle_open_2.in                 # open 命名空间恢复补充输入
│       ├── pickle_open_2.expected.out       # 恢复补充用例期望响应
│       ├── pickle_open_scoped.in            # scoped open 环境序列化输入
│       ├── pickle_open_scoped.expected.out  # scoped open 序列化期望响应
│       ├── pickle_open_scoped_2.in          # scoped open 恢复补充输入
│       ├── pickle_open_scoped_2.expected.out # scoped open 恢复期望响应
│       ├── pickle_proof_state_1.in           # tactic 证明状态序列化输入一
│       ├── pickle_proof_state_1.expected.out # 证明状态序列化期望响应一
│       ├── pickle_proof_state_2.in           # tactic 证明状态序列化输入二
│       ├── pickle_proof_state_2.expected.out # 证明状态序列化期望响应二
│       ├── pickle_proof_state_env.in         # 关联环境的证明状态序列化输入
│       ├── pickle_proof_state_env.expected.out # 关联环境证明状态期望响应
│       ├── pickle_scoped_notation.in         # scoped notation 序列化测试输入
│       ├── pickle_scoped_notation_2.in       # scoped notation 恢复补充输入
│       ├── proof_step.in                    # tactic 单步执行测试输入
│       ├── proof_step.expected.out          # tactic 单步执行期望响应
│       ├── readme.in                        # README 示例命令测试输入
│       ├── readme.expected.out              # README 示例命令期望响应
│       ├── sorry_hypotheses.in               # sorry 假设和目标信息测试输入
│       ├── sorry_hypotheses.expected.out     # sorry 假设期望响应
│       ├── synthesize_placeholder.in         # 合成占位符处理测试输入
│       ├── synthesize_placeholder.expected.out # 合成占位符期望响应
│       ├── tactic_mode_sorry.in              # tactic 模式 sorry 测试输入
│       ├── tactic_mode_sorry.expected.out    # tactic 模式 sorry 期望响应
│       ├── tactic_sorry.in                  # tactic sorry 处理测试输入
│       ├── tactic_sorry.expected.out        # tactic sorry 期望响应
│       ├── term_sorry.in                    # term 模式 sorry 测试输入
│       ├── term_sorry.expected.out          # term 模式 sorry 期望响应
│       ├── trace_simp.in                    # simp trace 消息测试输入
│       ├── trace_simp.expected.out          # simp trace 期望响应
│       ├── unfinished_tactic_block.in        # 未完成 tactic 块测试输入
│       ├── unfinished_tactic_block.expected.out # 未完成 tactic 块期望响应
│       ├── unknown_environment.in            # 未知环境标识错误测试输入
│       ├── unknown_environment.expected.out  # 未知环境错误期望响应
│       ├── unknown_proof_state.in            # 未知证明状态错误测试输入
│       ├── unknown_proof_state.expected.out  # 未知证明状态期望响应
│       ├── unknown_tactic.in                 # 未知 tactic 错误测试输入
│       ├── unknown_tactic.expected.out       # 未知 tactic 期望响应
│       ├── variables.in                     # 变量与局部上下文测试输入
│       ├── variables.expected.out           # 变量上下文期望响应
│       └── Mathlib/                         # REPL 与 Mathlib 的集成测试工程
│           ├── .gitignore                   # 忽略 Mathlib 测试生成文件
│           ├── H20231110.sh                 # 单独运行 H20231110 Mathlib 用例
│           ├── lake-manifest.json           # Mathlib 测试工程依赖锁定清单
│           ├── lakefile.toml                # Mathlib 测试库与依赖配置
│           ├── lean-toolchain               # 测试子工程使用的 Lean 工具链
│           ├── ReplMathlibTests.lean         # 汇总 Mathlib REPL 测试模块
│           ├── test.sh                      # 下载缓存、构建 Mathlib 并运行集成用例
│           └── test/                        # 对应 Mathlib 证明/解析行为的用例
│               ├── 20240209.in              # 20240209 定理输入
│               ├── 20240209.expected.out    # 20240209 期望响应
│               ├── 20240209.lean            # 20240209 Lean 编译测试
│               ├── exact.in                 # exact tactic 测试输入
│               ├── exact.expected.out       # exact tactic 期望响应
│               ├── H20231020.in             # H20231020 定理输入
│               ├── H20231020.expected.out   # H20231020 期望响应
│               ├── H20231020.lean           # H20231020 Lean 编译测试
│               ├── H20231110.in             # H20231110 定理输入
│               ├── H20231110.expected.out   # H20231110 期望响应
│               ├── H20231115.in             # H20231115 定理输入一
│               ├── H20231115.expected.out   # H20231115 定理期望响应一
│               ├── H20231115_2.in           # H20231115 定理输入二
│               ├── H20231115_2.expected.out # H20231115 定理期望响应二
│               ├── H20231115_3.in           # H20231115 定理输入三
│               ├── H20231115_3.expected.out # H20231115 定理期望响应三
│               ├── H20231214.in             # H20231214 定理输入
│               ├── H20231214.lean           # H20231214 Lean 编译测试
│               ├── H20231215.in             # H20231215 定理输入一
│               ├── H20231215.expected.out   # H20231215 定理期望响应一
│               ├── H20231215_2.in           # H20231215 定理输入二
│               ├── H20231215_2.expected.out # H20231215 定理期望响应二
│               ├── import_Mathlib.lean      # Mathlib 导入与 Lean 编译测试
│               ├── induction.in             # induction tactic 测试输入
│               ├── induction.expected.out   # induction tactic 期望响应
│               ├── induction.lean           # induction tactic Lean 编译测试
│               ├── on_goal.in               # 指定目标状态处理测试输入
│               ├── on_goal.expected.out     # 指定目标状态期望响应
│               ├── pickle.in                # Mathlib 环境序列化测试输入
│               ├── pickle.expected.out      # Mathlib 环境序列化期望响应
│               ├── pickle_2.in              # Mathlib 环境恢复补充输入
│               └── pickle_2.expected.out    # 恢复补充用例期望响应
└── utils/                                   # Lean 证明清理、修复和组装工具
    ├── convert_lean_to_json.py              # Lean 声明转换为 JSON 数据
    ├── extract_lemmas_from_sorry.py         # 从未完成目标提取子引理
    ├── hint_repair.py                       # 使用 Lean 提示修复证明
    ├── proof_assembler.py                   # 递归展开并组装子证明
    ├── sorrify.py                           # 证明树解析和无效片段占位
    └── syntax_repair.py                     # Lean 生成代码语法与格式清理
```
