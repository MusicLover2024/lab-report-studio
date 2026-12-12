"""内置大模型接入层：OpenAI 兼容 / Anthropic / Ollama，全程只用标准库 urllib。

设计取舍
--------
* **不新增依赖**。装一个 openai SDK 要多 20MB 依赖，而这个项目要能 ``pipx install``
  一次到位，所以直接用 urllib 打 HTTP。
* **OpenAI 兼容优先**。DeepSeek、通义千问（DashScope 兼容模式）、Kimi、智谱、
  vLLM、Ollama 的 /v1 都能用同一套 ``/chat/completions``，改 base_url 就行。
* **无 Key 也能跑**。``available()`` 返回 False 时上层自动退回离线脚手架
  （``lrg.writers``），不会因为没配 API 就生成失败。

配置优先级（高 → 低）
--------------------
1. 命令行：``--provider --model --base-url --api-key``
2. 环境变量：``LRG_API_KEY`` / ``LRG_PROVIDER`` / ``LRG_MODEL`` / ``LRG_BASE_URL``
3. ``.lrg.json`` 里的 ``llm`` 段（``lrg init --provider ...`` 写入）
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_BASE = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "dashscope": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "moonshot": "https://api.moonshot.cn/v1",
    "zhipu": "https://open.bigmodel.cn/api/paas/v4",
    "anthropic": "https://api.anthropic.com",
    "ollama": "http://127.0.0.1:11434",
}

DEFAULT_MODEL = {
    "openai": "gpt-4o-mini",
    "deepseek": "deepseek-chat",
    "dashscope": "qwen-plus",
    "moonshot": "moonshot-v1-8k",
    "zhipu": "glm-4-flash",
    "anthropic": "claude-3-5-sonnet-latest",
    "ollama": "qwen2.5:7b",
}


class LLMError(RuntimeError):
    """调用失败（网络/鉴权/返回格式）。消息里带怎么修。"""


@dataclass
class LLMConfig:
    provider: str = "openai"
    model: str = ""
    base_url: str = ""
    api_key: str = ""
    temperature: float = 0.4
    timeout: int = 120
    max_tokens: int = 4000
    extra: dict = field(default_factory=dict)

    # -- 解析 -------------------------------------------------------
    @classmethod
    def resolve(cls, **overrides) -> "LLMConfig":
        cfg = cls()
        for k, v in overrides.items():
            if v not in (None, ""):
                setattr(cfg, k, v)

        # 3) 配置文件
        try:
            from .config import load as load_cfg
            local = load_cfg() or {}
        except Exception:                                     # noqa: BLE001
            local = {}
        llm = local.get("llm") or {}
        if not overrides.get("provider") and llm.get("provider"):
            cfg.provider = llm["provider"]
        if not overrides.get("model") and llm.get("model"):
            cfg.model = llm["model"]
        if not overrides.get("base_url") and llm.get("base_url"):
            cfg.base_url = llm["base_url"]
        if not overrides.get("api_key"):
            env_name = llm.get("api_key_env") or "LRG_API_KEY"
            cfg.api_key = llm.get("api_key") or os.environ.get(env_name, "") \
                or os.environ.get("LRG_API_KEY", "")

        # 2) 环境变量
        cfg.provider = os.environ.get("LRG_PROVIDER") or cfg.provider
        cfg.model = os.environ.get("LRG_MODEL") or cfg.model
        cfg.base_url = os.environ.get("LRG_BASE_URL") or cfg.base_url
        cfg.api_key = os.environ.get("LRG_API_KEY") or cfg.api_key

        # 1) 命令行（overrides 再压一次，避免被环境变量盖掉）
        for k, v in overrides.items():
            if v not in (None, ""):
                setattr(cfg, k, v)

        cfg.provider = (cfg.provider or "openai").lower()
        cfg.base_url = (cfg.base_url or DEFAULT_BASE.get(cfg.provider, DEFAULT_BASE["openai"])).rstrip("/")
        cfg.model = cfg.model or DEFAULT_MODEL.get(cfg.provider, "gpt-4o-mini")
        return cfg

    @property
    def kind(self) -> str:
        if self.provider == "anthropic":
            return "anthropic"
        if self.provider == "ollama":
            return "ollama"
        return "openai"

    def available(self) -> bool:
        if self.kind in ("ollama",):
            return True
        return bool(self.api_key)

    def describe(self) -> str:
        key = "已配置" if self.api_key else ("本地无需" if self.kind == "ollama" else "未配置")
        return f"{self.provider}/{self.model} @ {self.base_url}（API Key {key}）"

    def to_dict(self) -> dict:
        d = {"provider": self.provider, "model": self.model, "base_url": self.base_url,
             "temperature": self.temperature, "timeout": self.timeout}
        if self.api_key:
            d["api_key"] = "***"
        return d


# ------------------------------------------------------------------ HTTP
def _post(url: str, payload: dict, headers: dict, timeout: int) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:                       # 4xx/5xx
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:600]
        except Exception:                                     # noqa: BLE001
            pass
        hint = {
            401: "API Key 不对或没传（--api-key / 环境变量 LRG_API_KEY）",
            403: "这个 Key 没有该模型的权限",
            404: "base_url 或 model 名写错了",
            429: "触发限流，等几秒或换小模型",
        }.get(e.code, "服务端报错")
        raise LLMError(f"HTTP {e.code}：{hint}。原始返回：{body}") from None
    except urllib.error.URLError as e:
        raise LLMError(f"连不上 {url}：{e.reason}。"
                       f"若是本地 Ollama，先确认 `ollama serve` 在跑。") from None
    except TimeoutError:
        raise LLMError(f"请求超时（{timeout}s）。长文本可先减 --max-tokens 或缩短目标。") from None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise LLMError(f"返回不是 JSON：{raw[:300]}") from None


def chat(messages: list[dict], cfg: LLMConfig | None = None, *,
         system: str | None = None, json_mode: bool = False,
         temperature: float | None = None, max_tokens: int | None = None) -> str:
    """发一轮对话，返回纯文本。``messages`` 形如 [{"role":"user","content":"..."}]。"""
    cfg = cfg or LLMConfig.resolve()
    if not cfg.available():
        raise LLMError("没有可用的 API Key。三条路：① `lrg init --provider deepseek "
                       "--api-key sk-xxx`；② 设环境变量 LRG_API_KEY；③ 加 --offline "
                       "用内置脚手架模板。")
    temp = cfg.temperature if temperature is None else temperature
    mtok = max_tokens or cfg.max_tokens
    msgs = list(messages)
    if system:
        msgs = [{"role": "system", "content": system}] + msgs

    if cfg.kind == "anthropic":
        sys_txt = system or ""
        body = {
            "model": cfg.model,
            "max_tokens": mtok,
            "temperature": temp,
            "system": sys_txt,
            "messages": [m for m in messages if m["role"] != "system"],
        }
        headers = {"x-api-key": cfg.api_key, "anthropic-version": "2023-06-01"}
        data = _post(f"{cfg.base_url}/v1/messages", body, headers, cfg.timeout)
        parts = data.get("content") or []
        out = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        if not out:
            raise LLMError(f"Anthropic 返回里没有 content：{str(data)[:300]}")
        return out

    if cfg.kind == "ollama":
        body = {"model": cfg.model, "messages": msgs, "stream": False,
                "options": {"temperature": temp}}
        if json_mode:
            body["format"] = "json"
        data = _post(f"{cfg.base_url}/api/chat", body, {}, cfg.timeout)
        msg = data.get("message") or {}
        if "content" not in msg:
            raise LLMError(f"Ollama 返回异常：{str(data)[:300]}")
        return msg["content"]

    body = {"model": cfg.model, "messages": msgs, "temperature": temp,
            "max_tokens": mtok}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    data = _post(f"{cfg.base_url}/chat/completions", body,
                 {"Authorization": f"Bearer {cfg.api_key}"}, cfg.timeout)
    choices = data.get("choices") or []
    if not choices:
        raise LLMError(f"返回里没有 choices：{str(data)[:300]}")
    return (choices[0].get("message") or {}).get("content") or ""


# ------------------------------------------------------------------ JSON
def _extract_json(text: str) -> Any:
    """从可能带 ```json 围栏或前后废话的回答里抠出第一个完整 JSON。"""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("```", 2)[1] if t.count("```") >= 2 else t
        t = t.lstrip("json").strip() if t.lower().startswith("json") else t
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = t.find(open_ch)
        if start < 0:
            continue
        depth, in_str, esc = 0, False, False
        for i in range(start, len(t)):
            c = t[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == open_ch:
                depth += 1
            elif c == close_ch:
                depth -= 1
                if depth == 0:
                    frag = t[start:i + 1]
                    try:
                        return json.loads(frag)
                    except json.JSONDecodeError:
                        break
    raise LLMError(f"模型返回的不是合法 JSON：{text[:300]}")


def chat_json(messages: list[dict], cfg: LLMConfig | None = None, *,
              system: str | None = None, temperature: float | None = None,
              max_tokens: int | None = None) -> Any:
    txt = chat(messages, cfg, system=system, json_mode=True,
               temperature=temperature, max_tokens=max_tokens)
    return _extract_json(txt)


def ping(cfg: LLMConfig | None = None) -> tuple[bool, str]:
    """连通性自检：`lrg init --test` / `lrg llm --test` 用。"""
    cfg = cfg or LLMConfig.resolve()
    if not cfg.available():
        return False, f"{cfg.describe()} —— 没有 API Key"
    try:
        out = chat([{"role": "user", "content": "只回复 OK 两个字母"}], cfg,
                   temperature=0, max_tokens=16)
        return True, f"{cfg.describe()} 连通，返回：{out.strip()[:20]}"
    except LLMError as e:
        return False, f"{cfg.describe()} 失败：{e}"


def config_path() -> Path:
    from .config import global_path
    return global_path()
