import os

import httpx
from dotenv import load_dotenv

load_dotenv()
BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434").rstrip("/")
MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:1.5b")


def _request(method, path, **kwargs):
    try:
        response = httpx.request(method, BASE_URL + path, trust_env=False, **kwargs)
        response.raise_for_status()
        data = response.json()
    except httpx.TimeoutException as exc:
        raise TimeoutError("Ollama timed out. Try again.") from exc
    except (httpx.RequestError, httpx.InvalidURL) as exc:
        raise ConnectionError("Cannot reach Ollama. Check OLLAMA_BASE_URL.") from exc
    except httpx.HTTPStatusError as exc:
        if path == "/api/chat" and exc.response.status_code == 404:
            raise RuntimeError(f"Check that {MODEL} is installed in Ollama.") from exc
        raise RuntimeError(f"Ollama returned HTTP {exc.response.status_code}.") from exc
    except ValueError as exc:
        raise RuntimeError("Ollama returned invalid JSON.") from exc
    if not isinstance(data, dict) or data.get("error"):
        raise RuntimeError("Ollama returned an invalid response.")
    return data


def list_models() -> list[str]:
    models = _request("GET", "/api/tags", timeout=5).get("models")
    if not isinstance(models, list):
        raise RuntimeError("Ollama returned an invalid model list.")
    names = []
    for model in models:
        if not isinstance(model, dict) or not isinstance(model.get("name"), str):
            raise RuntimeError("Ollama returned an invalid model entry.")
        names.append(model["name"])
    return names


def check_model_health() -> dict:
    try:
        models = list_models()
    except (ConnectionError, TimeoutError, RuntimeError):
        return {"model": MODEL, "reachable": False, "installed": False}
    installed = MODEL in models or f"{MODEL}:latest" in models
    return {"model": MODEL, "reachable": True, "installed": installed}


def generate_response(messages) -> str:
    history = [{"role": m["role"], "content": m["content"]} for m in messages]
    data = _request(
        "POST",
        "/api/chat",
        json={"model": MODEL, "messages": history, "stream": False},
        timeout=httpx.Timeout(180, connect=5),
    )
    message = data.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Ollama returned an empty or invalid message.")
    return content
