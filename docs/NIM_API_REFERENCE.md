# NVIDIA NIM API Reference (`Team RED_APPLE`)

> Exact parameters verified directly from `build.nvidia.com` model pages & NVIDIA documentation (`26 Nov 2026`).  
> **Endpoint base:** `https://integrate.api.nvidia.com/v1`  
> **Auth:** Load `NVIDIA_API_KEY` exclusively via `python-dotenv` / `os.getenv("NVIDIA_API_KEY")` (stored in `.env`, never hardcoded).  
> **Rate Limit:** Up to `40 RPM` | `10,000 req/day`.

---

## 1. Chat Completions (`nemotron-3.5-super-vl-120b-a12b` & `nemotron-3-ultra-550b-a55b`)

### Verified Parameters
* `nvidia/nemotron-3.5-super-vl-120b-a12b`: supports `temperature`, `top_p`, `max_tokens`, `seed`, `stop`, `response_format`, `stream`, and `chat_template_kwargs: {"enable_thinking": False}` (default reasoning can also be toggled via `low_effort: True` when thinking is enabled).
* `nvidia/nemotron-3-ultra-550b-a55b`: supports `temperature`, `top_p`, `max_tokens`, `seed`, `stream`, and `chat_template_kwargs: {"enable_thinking": False}` (and optional `"force_nonempty_content": True` if needed).

### A. Zero-Dependency `requests.post` Helper (Recommended for Kaggle/Colab Consistency)
```python
import os
import time
import requests
from dotenv import load_dotenv

load_dotenv()
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY")
if not NVIDIA_API_KEY:
    raise RuntimeError("Missing NVIDIA_API_KEY in environment / .env")

NIM_CHAT_URL = "https://integrate.api.nvidia.com/v1/chat/completions"

def call_nim_chat(
    messages: list[dict],
    model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b",
    max_tokens: int = 1024,
    temperature: float = 0.0,
    seed: int = 42,
    enable_thinking: bool = False,
    response_format: dict | None = None,
    max_retries: int = 5,
) -> str:
    headers = {
        "Authorization": f"Bearer {NVIDIA_API_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "top_p": 1.0 if temperature == 0.0 else 0.95,
        "max_tokens": max_tokens,
        "seed": seed,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": enable_thinking},
    }
    if response_format is not None:
        payload["response_format"] = response_format

    last_err = None
    for attempt in range(max_retries):
        resp = requests.post(NIM_CHAT_URL, headers=headers, json=payload, timeout=90)
        if resp.status_code == 200:
            data = resp.json()
            content = data["choices"][0]["message"].get("content")
            if not content:
                raise RuntimeError(f"Empty response content from NIM: {data}")
            return content.strip()
        if resp.status_code in (429, 500, 502, 503, 504):
            wait = min(30, 2 ** (attempt + 1))
            time.sleep(wait)
            last_err = f"HTTP {resp.status_code}: {resp.text[:300]}"
            continue
        raise RuntimeError(f"NIM request failed ({resp.status_code}): {resp.text[:300]}")
    raise RuntimeError(f"NIM request exhausted retries: {last_err}")
```

### B. Official `openai` SDK Equivalent (from Model Card)
```python
import os
from openai import OpenAI

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.environ["NVIDIA_API_KEY"],
)

completion = client.chat.completions.create(
    model="nvidia/nemotron-3.5-super-vl-120b-a12b",  # or "nvidia/nemotron-3-ultra-550b-a55b"
    messages=[{"role": "user", "content": "..."}],
    temperature=0.0,
    top_p=1.0,
    max_tokens=1024,
    seed=42,
    extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    stream=False,
)
print(completion.choices[0].message.content)
```

---

## 2. Embeddings (`nvidia/nemotron-3.5-embed-8b`)

### Critical Parameter: `input_type` (Required)
* `input_type="passage"` — when embedding documents / retrieval pool items (`train.csv` index).
* `input_type="query"` — when embedding queries (`test.csv` or classification samples).
* For pure symmetric feature extraction (`train` + `test` into Linear/LogisticRegression), use the same `input_type` (`"query"`) consistently across both `train` and `test`.

### `requests.post` Batch Embedding Helper
```python
import numpy as np

NIM_EMBED_URL = "https://integrate.api.nvidia.com/v1/embeddings"

def get_nim_embeddings(
    texts: list[str],
    model: str = "nvidia/nemotron-3.5-embed-8b",
    input_type: str = "query",
    batch_size: int = 32,
    max_retries: int = 5,
) -> np.ndarray:
    headers = {
        "Authorization": f"Bearer {NVIDIA_API_KEY}",
        "Content-Type": "application/json",
    }
    vecs = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i:i + batch_size]
        payload = {
            "model": model,
            "input": batch,
            "input_type": input_type,
        }
        for attempt in range(max_retries):
            resp = requests.post(NIM_EMBED_URL, headers=headers, json=payload, timeout=90)
            if resp.status_code == 200:
                items = sorted(resp.json()["data"], key=lambda x: x["index"])
                vecs.append(np.array([it["embedding"] for it in items], dtype=np.float32))
                break
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(min(30, 2 ** (attempt + 1)))
                continue
            raise RuntimeError(f"NIM embed error ({resp.status_code}): {resp.text[:300]}")
        else:
            raise RuntimeError(f"NIM embed exhausted retries at batch {i}")
        time.sleep(1.6)  # stays safely under 40 RPM
    E = np.vstack(vecs)
    return E / np.clip(np.linalg.norm(E, axis=1, keepdims=True), 1e-9, None)
```

*(Note: verify `NVIDIA_API_KEY` works cleanly with `https://integrate.api.nvidia.com/v1/embeddings` on a 5-row test at 6:00 PM before building a full run around it.)*
