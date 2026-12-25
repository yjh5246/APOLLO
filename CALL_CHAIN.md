# `repair.py` 调用链条

本文从 [`repair.py:46`](repair.py#L46) 的 `manager.run()` 开始，说明 Apollo 从定理修复到最终 Lean 证明组装的完整调用逻辑。

## 总体流程

```mermaid
flowchart TD
    A[repair.py: manager.run] --> B[ApolloRepair.run]
    B --> C[preprocess_code]
    C --> D[fix_code attempt1]
    D --> E[SyntaxCorrector.correct_text]
    E --> F[verify_lean4_file]
    F --> G{初始代码是否通过}
    G -->|否| H[ProofTree]
    H --> I[Sorrifier.verify_and_fix_tree]
    I --> J[替换为 sorry]
    G -->|是| J2[保留修正代码]
    J --> K[ProofRepairer.repair_proof]
    J2 --> K
    K --> L[写入 main_theorem.lean]
    L --> M[LemmaExtractor.get_lemmas]
    M --> N[get_deepseek_format_proofs]
    N --> O[写入 rec_1.jsonl]
    O --> P[launch_llm]
    P --> Q[加载 Kimina 配置]
    Q --> R[启动 Lean 验证进程]
    Q --> S[启动 LLM 生成进程]
    R --> T[SearchProcess]
    S --> T
    T --> U[Sampling.sample]
    U --> V[提交 32 次 Generator 请求]
    V --> W[模型生成候选证明]
    W --> X[提交 REPL 验证]
    X --> Y{证明是否完成}
    Y -->|成功| Z[写 success pkl]
    Y -->|失败| AA[写 failure pkl]
    Z --> AB[generate_main_theorem_files]
    AA --> AC[提示修复或递归 fix_code]
    AC --> AB
    AB --> AD[LeanProofAssembler.assemble_full_proof]
    AD --> AE[递归展开 sorry]
    AE --> AF[assembled_main_theorem.lean]
    AF --> AG[run 返回文件路径]
```

## 1. 创建 ApolloRepair

在 [`repair.py:25-43`](repair.py#L25-L43) 中创建 `ApolloRepair`：

- `code`：待修复的 Lean 定理。
- `lemma_name='test'`：日志和引理命名。
- `config='configs/baseline_sampling_kimina_prover.py'`：模型及并发配置。
- `rec_depth=2`：最多递归修复两层。
- `log_dir='logs/test'`：保存结果、候选证明和中间状态。

构造函数位于 [`apollo.py:34-69`](apollo.py#L34-L69)。构造过程主要保存参数、创建日志目录，并保存两个 Lean 配置字段：

- `options`：控制类型打印的多个 `set_option`。
- `default_header`：Mathlib、Aesop、命名空间和打印选项。

## 2. 调用 `run()`

[`manager.run()`](repair.py#L46) 调用 [`ApolloRepair.run()`](apollo.py#L71-L89)。

`run()` 依次执行：

```text
run()
  -> preprocess_code(code)
  -> fix_code(...)
  -> LeanProofAssembler
  -> assemble_full_proof()
  -> 写 assembled_main_theorem.lean
  -> 返回完整 proof 路径
```

## 3. 添加打印选项

[`preprocess_code()`](apollo.py#L54-L69) 搜索第一行 `theorem` 或 `lemma`，并在声明前插入类型显示选项。

生成的代码随后交给：

```python
fix_code(
    code=code,
    attempt=1,
    log_dir=self.log_dir,
    is_root=True,
)
```

## 4. 修复根定理

[`fix_code()`](apollo.py#L91-L143) 是核心递归入口。

首先检查根目录是否已有：

- `logs/test/main_theorem.lean`
- `logs/test/rec_1.jsonl`

若文件不存在，则执行首次修复。

### 4.1 语法修正

调用：

```python
SyntaxCorrector(code).correct_text()
```

实现位于 [`utils/syntax_repair.py:166`](utils/syntax_repair.py#L166)。它会执行：

- 修正 `rw`。
- 修正 `:= by`。
- 删除注释。
- 清理多余换行和空格。
- 将 `admit` 替换为 `sorry`。
- 规范缩进。
- 应用常见 Lean 生成格式修正。

### 4.2 初始 Lean 验证

调用：

```python
verify_lean4_file(code_corrected)
```

实现位于 [`prover/lean/verifier.py:31`](prover/lean/verifier.py#L31)。

它会：

1. 将代码 JSON 序列化。
2. 通过 `lake exe repl` 发送给 Lean。
3. 解析 REPL 返回的：
   - `sorries`
   - `tactics`
   - `errors`
   - `warnings`
   - `infos`
4. 根据错误和 `sorry` 信息计算：
   - `pass`
   - `complete`

### 4.3 原始证明无法通过时

进入：

```python
ProofTree(code_corrected)
ProofTree.parse_lean_with_dot_subcases()
ProofTree.fix_inline_have_text()
Sorrifier(...).verify_and_fix_tree()
```

相关实现位于 [`utils/sorrify.py:10`](utils/sorrify.py#L10)。作用包括：

- 将 Lean 代码解析成缩进证明树。
- 定位失败行或未完成目标。
- 给缺失的子证明节点插入 `sorry`。
- 防止局部错误影响整个证明结构。
- 如果解析异常，回退为：

```lean
theorem ... := by
  sorry
```

### 4.4 通用 tactic 修复

随后调用：

```python
ProofRepairer(code_corrected_sorry, verify_lean4_file).repair_proof()
```

实现位于 [`utils/hint_repair.py:9`](utils/hint_repair.py#L9)。流程为：

1. 将 `sorry` 替换为 `hint`。
2. 读取 Lean 给出的 tactic 建议。
3. 用第一条唯一建议替换 `sorry`。
4. 剩余 `sorry` 尝试：

```lean
try norm_cast
try norm_num
try simp_all
try ring_nf at *
try native_decide
try linarith
try nlinarith
```

修复后的代码保存为：

```text
logs/test/main_theorem.lean
```

## 5. 提取子引理

调用：

```python
LemmaExtractor(final_code, verify_lean4_file).get_lemmas()
```

实现位于 [`utils/extract_lemmas_from_sorry.py:8`](utils/extract_lemmas_from_sorry.py#L8)。

每个 `sorry` 对应一次 Lean proof state：

```text
existing context
  ⊢ goal
```

随后生成独立引理：

```lean
lemma test_N
  (context) :
  goal := by
  sorry
```

再调用：

```python
get_deepseek_format_proofs(lemmas)
```

该函数将引理转换为模型数据格式：

```json
{
  "name": "...",
  "header": "...",
  "formal_statement": "...",
  "formal_proof": "..."
}
```

最终写入：

```text
logs/test/rec_1.jsonl
```

## 6. 启动 LLM 采样

调用：

```python
launch_llm("logs/test/rec_1.jsonl", config, "logs/test")
```

入口位于 [`prover/launch_solver.py:16`](prover/launch_solver.py#L16)。该函数依次：

1. 调用 `load_config()` 加载 [`baseline_sampling_kimina_prover.py`](configs/baseline_sampling_kimina_prover.py)。
2. 读取：
   - 模型：`AI-MO/Kimina-Prover-Preview-Distill-7B`
   - 温度：`0.6`
   - 最大 token：`15000`
   - 每个引理采样数：`32`
   - Lean 验证并发数：`8`
3. 创建 `DataLoader`。
4. 创建 `Lean4ServerScheduler`。
5. 创建 `GeneratorProcess`。
6. 创建 `SearchProcess`。
7. 启动搜索进程和模型进程。
8. 等待所有进程退出。

配置位于 [`configs/baseline_sampling_kimina_prover.py:10`](configs/baseline_sampling_kimina_prover.py#L10)。

## 7. 采样过程

每个 `SearchProcess` 调用：

```text
Sampling.sample()
  -> 32 次 generator_submit_request()
  -> GeneratorProcess 使用 Kimina 模型生成候选证明
  -> SearchProcess 等待返回文本
  -> verifier_submit_request()
  -> Lean4ServerScheduler 调用 lake exe repl
```

候选证明组合为：

```lean
header
formal_statement
生成的 formal_proof
tailer
```

然后交给 Lean 验证。

采样实现位于：

- [`prover/algorithms/sampling.py`](prover/algorithms/sampling.py)
- [`prover/workers/search.py`](prover/workers/search.py)
- [`prover/workers/generator.py`](prover/workers/generator.py)

## 8. 成功和失败结果

结果保存在子目录中的：

```text
success-*.pkl
failure-*.pkl
```

成功记录包含：

- `result.complete == true`
- `result.verified_code`
- `proof_code`
- `formal_statement`

失败记录包含：

- `result`
- `proof_code`
- `formal_statement`

保存逻辑位于 [`prover/workers/search.py:45`](prover/workers/search.py#L45)。

## 9. 主定理汇总与递归

随后进入：

```python
generate_main_theorem_files(log_dir, attempt)
```

实现位于 [`apollo.py:145-207`](apollo.py#L145-L207)。

遍历 `logs/test` 下的子目录：

- 如果存在 `success-*.pkl`
  - 读取完整验证后的 `verified_code`。
  - 写入子目录或根目录的 `main_theorem.lean`。
- 如果存在 `failure-*.pkl`
  - 读取失败记录。
  - 检查提示修复结果。
  - 成功时直接写入成功代码。
  - 失败时递归调用：

```python
self.fix_code(code, attempt + 1, fullpath, is_root=False)
```

递归深度最多为：

```text
attempt=1
attempt=2
```

当 `attempt > rec_depth=2` 时停止。

## 10. 最终证明组装

修复完成后，[`ApolloRepair.run()`](apollo.py#L71-L89) 创建：

```python
LeanProofAssembler(proof_root)
```

实现位于 [`utils/proof_assembler.py:8`](utils/proof_assembler.py#L8)。

它读取：

```text
logs/test/main_theorem.lean
```

遇到 `sorry` 时，根据当前目录名计算子目录：

```text
0_<lemma_name>_1
1_<lemma_name>_2
```

并递归读取：

1. 子目录的 `main_theorem.lean`。
2. 子目录的 `success-*.pkl`。
3. 最终用子证明文本替换根定理中的 `sorry`。

组装完成后写入：

```text
logs/test/assembled_main_theorem.lean
```

最后返回该路径：

```python
final_proof_path = manager.run()
```

完整终点为：

```text
repair.py
 -> ApolloRepair.run()
 -> fix_code() 及递归修复
 -> launch_llm()
 -> 模型采样
 -> Lean 验证
 -> generate_main_theorem_files()
 -> LeanProofAssembler
 -> assembled_main_theorem.lean
 -> 返回 final_proof_path
```
