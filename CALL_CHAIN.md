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

[`fix_code()`](apollo.py#L91-L143) 同时负责当前层级定理的预处理、验证修复、落盘和子目标数据准备。根定理由 [`run()`](apollo.py#L71-L89) 以 `attempt=1`、`log_dir=logs/test`、`is_root=True` 调用；递归处理子目标时则使用 `attempt + 1` 和对应子目录。

### 4.1 入口守卫和本地文件复用

函数开头先判断 `attempt > self.rec_depth`。若超过最大递归深度，会打印停止信息并直接返回，不再修复、提取引理或启动 LLM。

否则构造当前层级的两个路径：

```text
<log_dir>/main_theorem.lean
<log_dir>/rec_<attempt>.jsonl
```

后续有两处独立的缓存判断：

- 若 `main_theorem.lean` 已存在，直接读入作为 `final_code`，跳过语法修正、Lean 初始验证、Sorrifier 和 ProofRepairer。这是复用之前保存的当前层级定理。
- 若 `rec_<attempt>.jsonl` 已存在，跳过子引理提取和 JSONL 重写，但仍会继续执行后面的 `launch_llm()`。

所以文件存在并不代表整次流程直接结束；`main_theorem.lean` 和 `rec_<attempt>.jsonl` 分别控制两段不同的工作。函数参数 `is_root` 在当前实现中没有被读取，不参与分支决策。

### 4.2 没有 `main_theorem.lean` 时：文本标准化

调用：

```python
code_corrected = SyntaxCorrector(code).correct_text()
```

实现位于 [`utils/syntax_repair.py:166`](utils/syntax_repair.py#L166)。它是规则式文本整理，不会自行判断证明是否成立。实际操作包括：删除注释和大块注释、应用特定格式清理、替换 `split`/`admit` 等常见生成格式、修正 `rw` 和 `:= by`、整理多行 `have`、压缩空白并规范缩进。

整理后的代码会打印出来，然后进入一次 Lean 验证：

```python
verify_lean4_file(code_corrected)['pass']
```

验证器在 [`prover/lean/verifier.py:31`](prover/lean/verifier.py#L31) 将输入包装成 REPL JSON 请求，通过 `lake exe repl` 执行，并整理出 `errors`、`warnings`、`infos`、`sorries`、`pass` 和 `complete` 等字段。这里 `fix_code()` 只检查 `pass`，没有检查 `complete`：

- `pass=True` 表示没有 Lean error，不保证证明已完成。
- 代码里仍有 `sorry` 时，通常仍可能 `pass=True`，但 `complete=False`。

这一区别决定是否进入下一个分支。

### 4.3 初始验证失败：Sorrifier 将错误证明转成可提取的目标

当 `pass=False` 时，执行：

```text
ProofTree(code_corrected)
  -> parse_lean_with_dot_subcases()
  -> fix_inline_have_text()
  -> Sorrifier(...).verify_and_fix_tree()
```

实现主要位于 [`utils/sorrify.py`](utils/sorrify.py)。`ProofTree` 将代码按缩进和分支结构解析成节点树，并补齐某些缺失的 tactic 子节点；`fix_inline_have_text()` 处理内联 `have` 结构。随后 `Sorrifier` 再次调用验证器，根据 Lean error 的位置逐轮修改证明树：

1. 重新验证当前整段代码。
2. 如果错误定位在单行或多行证明节点，针对 `have`、分支、归纳子项或普通 tactic 行选择相应处理方式，无法可靠识别的节点会被清空/替换。
3. 把修改后的树重新输出为 Lean 代码，再次验证。
4. 循环上限按证明体行数估算，最多 75 轮；若仍无法处理，退回“主 theorem 声明保留，证明体整体变成 `by sorry`”。如果过程抛出异常，`verify_and_fix_tree()` 也会尝试使用这个整体回退形式；找不到 `:= by` 时则无法构造回退证明并抛错。

此阶段的目标不是证明成功，而是尽可能保留可编译的定理声明和仍有意义的局部证明，把剩余目标显式化为 `sorry`，供后续 hint 修复和子引理提取使用。

若初始验证 `pass=True`，则跳过 ProofTree/Sorrifier，直接把 `code_corrected` 作为 `code_corrected_sorry`。因此已经没有 error 但仍包含 `sorry` 的代码不会进入 Sorrifier。

### 4.4 对 `sorry` 尝试自动 tactic 修复

无论代码是从 Sorrifier 返回，还是因初始 `pass=True` 直接通过，都会调用：

```python
repairer = ProofRepairer(code_corrected_sorry, verify_lean4_file)
final_code = repairer.repair_proof()
```

实现位于 [`utils/hint_repair.py:20`](utils/hint_repair.py#L20)。其内部顺序是：

1. 将 `sorry` 临时替换成 `hint` 并运行 Lean，读取 `infos` 中的 tactic 建议。
2. 解析 Lean 建议列表；对只得到一条建议的目标，尝试用该 tactic 替换对应 `sorry`。
3. 对剩余含 `sorry` 的行插入一串尝试性 tactic：

```lean
try norm_cast
try norm_num
try simp_all
try ring_nf at *
try native_decide
try linarith
try nlinarith
```

4. 再次验证。若某行因为 tactic 已关闭目标而产生 `no goals to be solved`，移除对应错误行。
5. 返回处理后的代码。该步骤是启发式尝试，不保证消灭所有 `sorry`，也不在这里强制要求 `complete=True`。

随后 `fix_code()` 将 `final_code` 写入 `<log_dir>/main_theorem.lean`。该文件一旦存在，后续再次进入同一目录会从 4.1 的缓存分支读取它，而不会重新执行这段修复。

### 4.5 若没有 `rec_<attempt>.jsonl`：把未完成目标拆成子任务

只有当当前层级的 `rec_<attempt>.jsonl` 不存在时，才执行：

```text
LemmaExtractor(final_code, verify_lean4_file).get_lemmas()
  -> get_deepseek_format_proofs(lemmas)
  -> 写 rec_<attempt>.jsonl
```

`LemmaExtractor.get_lemmas()` 再次将 `final_code` 交给 Lean，读取每个 `sorry` 对应的 proof state，把局部上下文和目标整理为独立的 `lemma ... := by sorry`。然后 `get_deepseek_format_proofs()` 将这些 Lean lemma 转为模型所需的 JSON 记录，并写入当前 attempt 的 JSONL 文件。

如果没有 `sorry`，提取结果可以是空列表；代码仍会创建 JSONL 文件并继续走到 `launch_llm()`。因此是否“证明已完成”不是 `fix_code()` 在这里的退出条件。

### 4.6 调用 LLM 并推进当前层级

文件修复和 JSONL 准备完成后，无论 `main_theorem.lean` / JSONL 是本次生成还是从磁盘复用，都会执行：

```python
launch_llm(data_path, self.config, log_dir)
self.generate_main_theorem_files(log_dir, attempt)
```

`launch_llm()` 针对 JSONL 中的子目标采样并验证候选证明；完成后 `generate_main_theorem_files()` 检查成功/失败记录，更新当前层级证明，必要时调用 `fix_code(code, attempt + 1, child_dir, is_root=False)` 递归处理失败子目标。递归入口会重新应用同一套文件复用、验证修复和子目标提取逻辑。

当前调用顺序可以概括为：

```text
attempt 深度检查
  -> 判断 main_theorem.lean 是否可复用
     -> 否：SyntaxCorrector
       -> Lean 初验
          -> error：ProofTree + Sorrifier
          -> 无 error：跳过 Sorrifier（即使仍有 sorry）
       -> ProofRepairer 尝试 tactic
       -> 写 main_theorem.lean
  -> 判断 rec_<attempt>.jsonl 是否可复用
     -> 否：提取 sorry proof state -> 格式化 -> 写 JSONL
  -> launch_llm
  -> generate_main_theorem_files
  -> 需要时递归 fix_code(attempt + 1)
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

入口实现位于 [`prover/launch_solver.py`](prover/launch_solver.py)。在构造工作进程之前，它先做准备和运行条件检查：

1. `load_config(config)` 用 `SourceFileLoader` 加载 Python 配置，并把公开变量包装为 `AttrDict`，因此后面可用 `cfg.batch_size` 或 `cfg.model_path` 访问。
2. 确保 `log_dir` 存在，并读取可选的 `max_model_len`。
3. 调用 `torch.cuda.device_count()` 获取当前进程可见 GPU 数 `ngpus`；若小于 1，`assert ngpus >= 1` 立即终止，后续 DataLoader、验证器和生成进程都不会创建。

本例配置在 [`configs/baseline_sampling_kimina_prover.py`](configs/baseline_sampling_kimina_prover.py)：`model_path='AI-MO/Kimina-Prover-Preview-Distill-7B'`、`batch_size=4`、`n_search_procs=32`、`lean_max_concurrent_requests=8`、`lean_timeout=120`、`lean_memory_limit=10`。`model_args` 为 Kimina prompt 模式、temperature `0.6`、`max_tokens=15000`、`top_p=0.95`；采样器是 `Sampling`，每个问题 `sample_num=32`。这些值会分别传给后续队列、Lean worker、模型 worker 和采样器。

### 6.1 建立待处理问题队列：`DataLoader`

构造位置在 [`prover/launch_solver.py`](prover/launch_solver.py) 的 `launch_llm()` 中：

```python
DataLoader(
  data_path=data_path,
  data_split=cfg.get('data_split', None),
  data_repeat=cfg.get('data_repeat', 1),
  node_rank=node_rank,
  world_size=world_size,
  log_dir=log_dir,
)
```

`DataLoader` 实现在 [`prover/workers/data_loader.py`](prover/workers/data_loader.py)，构造时执行：

1. 创建 `multiprocessing.Manager` 管理的进程间 `Queue`，并创建互斥锁；`SearchProcess` 通过这个队列领取问题。
2. 扫描 `log_dir` 下已有的问题运行目录，检查每个 `run*` 子目录是否有 `finished_running.txt`。已经完成的 `(问题索引, 问题名/run编号)` 会加入 `done_set`，本轮跳过，便于断点续跑。
3. 逐行读取 `data_path` JSONL。对每条问题记录，按 `data_repeat` 生成运行编号 `run0`、`run1` 等。
4. 若配置了 `data_split`，只保留 `prob['split']` 属于所选 split 的记录；字符串 split 会先转为单元素列表。
5. 用 `todo_count % world_size == node_rank` 将待处理问题分配给当前分布式节点，避免多个节点重复处理同一条数据。
6. 将每项放入队列，元素结构为 `(prob_idx, prob_runname, deepcopy(prob))`，其中 `prob_runname` 类似 `test_lemma/run0`。

`data_loader.size()` 返回队列中当前待处理项数，稍后用于计算本节点要创建多少个搜索进程。每个搜索进程调用 `data_loader.get()` 取一项；队列空时返回 `(None, None, None)`，搜索循环据此退出。

### 6.2 建立 Lean 验证进程池：`Lean4ServerScheduler`

`launch_llm()` 随后创建 `Lean4ServerScheduler`，把 `lean_max_concurrent_requests`、`lean_memory_limit`、`lean_timeout` 传给它。本例对应最多 8 个验证 worker、每个 Lean 子进程的地址空间限制参数为 10 GB、单次 REPL 超时 120 秒。

实现位于 [`prover/lean/verifier.py`](prover/lean/verifier.py)：

1. 父类 `ProcessScheduler` 创建一个批量大小为 1 的 `TaskQueue`、共享请求状态字典、请求计数器和锁。
2. 按 `max_concurrent_requests` 创建 `Lean4ServerProcess` 子进程；每个进程共享同一个任务队列、结果字典和锁。
3. 构造函数立即启动这些 Lean worker，而不是等后面启动 `SearchProcess` 才启动。
4. 另启动一个监控进程，周期性清理运行时间超过 `timeout + 10` 秒的 `repl` 进程。

之后，`SearchProcess` 调用 `scheduler.verifier_submit_request(code)`。这是统一调度器映射出的 `ProcessScheduler.submit_request()`：它分配递增的 `request_id`，先在共享状态字典中登记 `None`，再把 `(提交时间, request_id, task)` 放入 Lean 任务队列。Lean worker 取出任务后调用 `verify_lean4_file()`，即运行 `lake exe repl`，完成后把结果写回对应 `request_id`。搜索进程用 `verifier_get_all_request_outputs()` 轮询并取回结果。

### 6.3 建立生成队列和模型进程：`ProcessScheduler` + `GeneratorProcess`

生成端由两部分组成，彼此不是同一个对象：

1. `ProcessScheduler(batch_size=cfg.batch_size, name='generator')` 创建 `generator` 任务队列和共享请求状态字典。本例 `batch_size=4`，生成 worker 每次最多从队列取 4 个请求组成一批。
2. 根据 `range(ngpus)` 创建 `GeneratorProcess` 对象列表，因此进程数量等于当前可见 GPU 数；每个对象收到自己的 `local_rank`。
3. 每个 `GeneratorProcess` 共享生成调度器的 `task_queue`、`request_statuses` 和 `lock`，并收到模型路径、采样参数、节点编号和可选的最大上下文长度。
4. 此时只是构造进程对象；真正加载模型发生在后面的 `p.start()` 启动子进程后、其 `run()` 中。`run()` 设置 `LOCAL_RANK` 和 `CUDA_VISIBLE_DEVICES`，指定设备，再通过 Transformers 加载 tokenizer、通过 vLLM 加载模型和 `SamplingParams`。

生成 worker 从队列取出一批带请求编号的问题记录，使用配置中的 `MODEL_FORMAT[mode]['prompt']` 生成模型提示；Kimina 模型会包装成 system/user chat messages 并调用 tokenizer 的 chat template。然后 vLLM 执行 `llm.generate()`，通过 output formatter 清理输出，最后把每个生成结果按请求编号写入共享状态字典。

### 6.4 组合统一调度接口：`Scheduler`

`Scheduler` 将两个专用调度器组合起来：

```python
Scheduler({
  'verifier': verifier_scheduler,
  'generator': generator_scheduler,
})
```

实现位于 [`prover/workers/scheduler.py`](prover/workers/scheduler.py)。它把两个子调度器的公开方法挂到统一对象上并加前缀，例如：

- `generator_submit_request()`、`generator_get_request_outputs()`：提交生成并取生成结果。
- `verifier_submit_request()`、`verifier_get_all_request_outputs()`：提交 Lean 验证并取验证结果。

`SearchProcess` 和 `Sampling` 因此只依赖这个统一的 `scheduler`，不用直接管理两个底层队列。

### 6.5 创建搜索进程：`SearchProcess`

搜索进程数量按下面的表达式确定：

```python
min(cfg.n_search_procs, data_loader.size())
```

本例最多创建 32 个；如果当前节点实际只剩 5 个待处理引理，则只创建 5 个，若队列为空则创建 0 个。每个 `SearchProcess` 收到：

- 唯一的进程编号 `i + node_rank * cfg.n_search_procs`。
- 同一个 `data_loader`。
- 同一个组合 `scheduler`。
- 模型 tokenizer 路径和配置 `cfg`。

构造阶段会从 `cfg.sampler['algorithm']` 取出 `Sampling` 类并实例化。采样器基类设置 tokenizer/提示格式、few-shot 配置及日志参数。此时不加载 vLLM 模型；模型在 `GeneratorProcess.run()` 中加载。

搜索进程的 `run()` 循环如下：

1. 从 DataLoader 领取一条问题，创建该问题对应的日志目录。
2. 调用 `Sampling.sample()`；它为同一引理向 generator 队列提交 `sample_num` 个请求，本例为 32 个，并逐个等待候选证明返回。
3. 将每份生成文本和该引理的 header、formal statement、tailer 拼成完整 Lean 候选代码。
4. 把候选代码提交给 verifier 队列，并等待所有验证结果。
5. 按 `result['complete']` 将候选分类为成功或失败，写入带时间戳的 `success-*.pkl` / `failure-*.pkl`。
6. 在该问题的 `run*` 目录写入 `finished_running.txt`，标记这个运行轮次已完成。
7. 再领取下一条问题；队列空时退出循环。

### 6.6 启动、等待和关闭顺序

`launch_llm()` 的实际顺序是：

1. 创建 DataLoader。
2. 创建 Lean4ServerScheduler；其内部 Lean worker 和监控进程在构造时就已启动。
3. 创建 generator ProcessScheduler 和 `GeneratorProcess` 对象列表；此时模型还未加载。
4. 创建组合 Scheduler。
5. 创建所有 SearchProcess 对象。
6. 先对所有搜索进程调用 `start()`。
7. 再对所有模型生成进程调用 `start()`；子进程启动后进入 `GeneratorProcess.run()` 并加载模型。搜索进程可能先提交生成请求，这些请求会暂存在共享生成队列，直到模型进程开始消费。
8. 对搜索进程逐一 `join()`；这会等待所有问题被领取、采样、验证、记录并完成。
9. 调用统一 `scheduler.close()`：它依次关闭 verifier 和 generator 的 TaskQueue。队列关闭后，阻塞在 `get()` 的 worker 会收到结束信号退出；Lean scheduler 还会 join 所有 Lean worker、停止监控进程并 join 监控进程。
10. 对所有 `GeneratorProcess` 调用 `join()`，等待模型进程完全退出，随后 `launch_llm()` 返回。

因此“等待所有进程退出”不是一个统一的全局 join：搜索进程先 join；然后关闭两个调度器的队列并等待 Lean worker；最后 join 模型进程。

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
