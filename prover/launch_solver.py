"""启动 LLM 采样与 Lean 校验进程，供 Apollo 修复流程调用。"""

import os
import copy
import time
import warnings
import argparse

from prover.workers import DataLoader, Scheduler, ProcessScheduler, SearchProcess
from prover.lean.verifier import Lean4ServerScheduler
from prover.utils import get_datetime, load_config, AttrDict


def launch_llm(data_path, config, log_dir, node_rank=0, world_size=1):
    """按配置加载待证明数据并运行生成、搜索和验证工作进程。"""
    cfg = load_config(config)
    os.makedirs(log_dir, exist_ok=True)

    max_model_len = cfg.get('max_model_len', None)

    generator_backend = cfg.get('generator_backend', 'local')
    if generator_backend == 'local':
        import torch
        from prover.workers import GeneratorProcess

        ngpus = torch.cuda.device_count()
        assert ngpus >= 1
        generator_process_class = GeneratorProcess
        generator_process_count = ngpus
    elif generator_backend == 'remote':
        from prover.workers.remote_generator import RemoteGeneratorProcess

        api_key_env = cfg.get('remote_api_key_env', 'APOLLO_LLM_API_KEY')
        if not os.environ.get(api_key_env):
            raise RuntimeError(
                f"Remote LLM API key is missing; set the {api_key_env} environment variable."
            )
        generator_process_class = RemoteGeneratorProcess
        generator_process_count = int(cfg.get('remote_workers', 1))
        if generator_process_count < 1:
            raise ValueError('remote_workers must be at least 1')
        print(
            f"LLM backend=remote configured: endpoint={cfg.remote_api_base}, "
            f"model={cfg.model_path}, workers={generator_process_count}",
            flush=True,
        )
    else:
        raise ValueError(f"Unsupported generator_backend: {generator_backend}")
    
    # create data loader
    data_loader = DataLoader(
        data_path=data_path,
        data_split=cfg.get('data_split', None),
        data_repeat=cfg.get('data_repeat', 1),
        node_rank=node_rank,
        world_size=world_size,
        log_dir=log_dir,
    )

    # build Lean verifier
    verifier_scheduler = Lean4ServerScheduler(
        max_concurrent_requests=cfg.lean_max_concurrent_requests,
        memory_limit=cfg.lean_memory_limit,
        timeout=cfg.lean_timeout,
        name='verifier',
    )

    # load LLM models on gpus
    generator_scheduler = ProcessScheduler(batch_size=cfg.batch_size, name='generator')
    if generator_backend == 'local':
        llm_processes = [
            generator_process_class(
                local_rank=local_rank,
                node_rank=node_rank,
                model_path=cfg.model_path,
                task_queue=generator_scheduler.task_queue,
                request_statuses=generator_scheduler.request_statuses,
                lock=generator_scheduler.lock,
                args=cfg.model_args,
                max_model_len=max_model_len,
            )
            for local_rank in range(generator_process_count)
        ]
    else:
        llm_processes = [
            generator_process_class(
                worker_id=worker_id,
                model_path=cfg.model_path,
                task_queue=generator_scheduler.task_queue,
                request_statuses=generator_scheduler.request_statuses,
                lock=generator_scheduler.lock,
                args=cfg.model_args,
                api_base=cfg.remote_api_base,
                api_key_env=cfg.get('remote_api_key_env', 'APOLLO_LLM_API_KEY'),
                timeout=cfg.get('remote_request_timeout', 180),
                max_retries=cfg.get('remote_max_retries', 3),
                system_prompt=cfg.get('remote_system_prompt', ''),
            )
            for worker_id in range(generator_process_count)
        ]

    # create a unified scheduler interface
    scheduler = Scheduler(dict(
        verifier=verifier_scheduler,
        generator=generator_scheduler,
    ))

    # launch search processes
    search_processes = [
        SearchProcess(
            idx=i+node_rank*cfg.n_search_procs,
            log_dir=log_dir,
            tokenizer_path=cfg.model_path,
            scheduler=scheduler,
            data_loader=data_loader,
            cfg=cfg,
        )
        for i in range(min(cfg.n_search_procs, data_loader.size()))
    ]
    for p in search_processes:
        p.start()
    print(f'Complete launching {len(search_processes)} SearchProcesses')

    for p in llm_processes:
        p.start()
    print(f'Complete launching {len(llm_processes)} LLMProcesses')

    for p in search_processes:
        p.join()
    print(f'All {len(search_processes)} SearchProcesses stopped')

    scheduler.close()

    for p in llm_processes:
        p.join()
    print(f'All {len(llm_processes)} LLMProcesses stopped')