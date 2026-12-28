"""通过 OpenAI-compatible Chat Completions API 生成候选证明。"""

import json
import multiprocessing as mp
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from prover.utils import MODEL_FORMAT


class RemoteGeneratorProcess(mp.Process):
    """从共享生成队列取请求并调用远程聊天补全接口。"""

    def __init__(
        self,
        worker_id,
        model_path,
        task_queue,
        request_statuses,
        lock,
        args,
        api_base,
        api_key_env,
        timeout=180,
        max_retries=3,
        system_prompt='',
    ):
        super().__init__()
        self.worker_id = worker_id
        self.model_path = model_path
        self.task_queue = task_queue
        self.request_statuses = request_statuses
        self.lock = lock
        self.args = args
        self.api_base = api_base.rstrip('/')
        self.api_key_env = api_key_env
        self.timeout = timeout
        self.max_retries = max_retries
        self.system_prompt = system_prompt
        self._connection_logged = False
        self.prompt_func = MODEL_FORMAT[args.mode]['prompt']
        self.output_func = MODEL_FORMAT[args.mode]['output']

    def run(self):
        api_key = os.environ.get(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing environment variable {self.api_key_env}")

        while True:
            inputs = self.task_queue.get()
            if inputs is None:
                break

            for _, request_id, item in inputs:
                prompt = ''.join([
                    item.get('_extra_header', str()),
                    self.prompt_func(item),
                    item.get('_extra_prompt', str()),
                ])
                try:
                    output = self.output_func(self._request(api_key, prompt))
                    if not output:
                        output = 'sorry'
                except Exception as error:
                    print(
                        f"Remote LLM worker {self.worker_id}, request {request_id} failed: {error}",
                        flush=True,
                    )
                    output = 'sorry'

                with self.lock:
                    self.request_statuses[request_id] = output

    def _request(self, api_key, prompt):
        messages = []
        if self.system_prompt:
            messages.append({'role': 'system', 'content': self.system_prompt})
        messages.append({'role': 'user', 'content': prompt})
        payload = {
            'model': self.model_path,
            'messages': messages,
            'temperature': self.args.temperature,
            'top_p': self.args.top_p,
            'max_tokens': self.args.max_tokens,
        }
        request = Request(
            f'{self.api_base}/chat/completions',
            data=json.dumps(payload).encode('utf-8'),
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            },
            method='POST',
        )

        for attempt in range(self.max_retries + 1):
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    result = json.loads(response.read().decode('utf-8'))
                content = result['choices'][0]['message']['content']
                if not self._connection_logged:
                    print(
                        f"Remote LLM request succeeded: worker={self.worker_id}, "
                        f"endpoint={self.api_base}, model={self.model_path}",
                        flush=True,
                    )
                    self._connection_logged = True
                return content
            except HTTPError as error:
                retryable = error.code == 429 or error.code >= 500
                if not retryable or attempt >= self.max_retries:
                    raise RuntimeError(f'Remote LLM returned HTTP {error.code}') from None
            except (URLError, TimeoutError, OSError) as error:
                if attempt >= self.max_retries:
                    raise RuntimeError(f'Remote LLM request failed: {error}') from None

            time.sleep(min(2 ** attempt, 8))

        raise RuntimeError('Remote LLM request exhausted retries')