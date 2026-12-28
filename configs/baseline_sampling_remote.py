"""通过 OpenAI-compatible 远程 Chat Completions API 采样 Lean 证明。"""

import os

from prover.utils import AttrDict
from prover.algorithms import Sampling

# Lean verifier
lean_max_concurrent_requests = 8
lean_memory_limit = 10
lean_timeout = 120

# Remote generator
generator_backend = 'remote'
remote_api_base = os.getenv('APOLLO_LLM_BASE_URL', 'https://api.openai.com/v1')
remote_api_key_env = 'APOLLO_LLM_API_KEY'
remote_workers = 4
remote_request_timeout = 180
remote_max_retries = 3
remote_system_prompt = 'You are an expert in mathematics and Lean 4.'

# The model id is provider-specific; override with APOLLO_LLM_MODEL if needed.
model_path = os.getenv('APOLLO_LLM_MODEL', 'gpt-4.1-mini')
batch_size = 1
mode = 'cot_goedel_v2'
pass_ = 32

model_args = AttrDict(
    mode=mode,
    temperature=0.6,
    max_tokens=8192,
    top_p=0.95,
)

# Search
n_search_procs = 16
sampler = dict(
    algorithm=Sampling,
    sample_num=pass_,
    log_interval=8,
)