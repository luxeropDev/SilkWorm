"""Minimal client for any service with the OpenAI chat-completions format."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import requests

KEY, URL, MODEL = "SILKWORM_LLM_API_KEY", "SILKWORM_LLM_BASE_URL", "SILKWORM_LLM_MODEL"
_LOCAL = {"localhost", "127.0.0.1", "::1"}
MAX_PROMPT, MAX_ANSWER = 60_000, 1_000_000


class AssistantError(RuntimeError):
    """The message is safe to show: no key, address details or server text."""


@dataclass(frozen=True)
class Settings:
    base_url: str
    model: str
    key: str = field(default="", repr=False)
    timeout: float = 300.0  # a local model on a processor is slow

    @property
    def host(self) -> str:
        return urlsplit(self.base_url).hostname or ""


def load_settings(environment=os.environ) -> Settings:
    """Raises AssistantError that explains what is missing."""
    key, url, model = (environment.get(name, "").strip() for name in (KEY, URL, MODEL))
    missing = [name for name, value in ((URL, url), (MODEL, model)) if not value]
    parts = urlsplit(url)
    local = parts.hostname in _LOCAL
    if not key and not local:
        missing.insert(0, KEY)
    if missing:
        raise AssistantError(f"Не заданы переменные: {', '.join(missing)}.")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise AssistantError(f"{URL} должен быть полным адресом, например https://сервис/v1.")
    if parts.scheme == "http" and not local:
        raise AssistantError(f"{URL} должен начинаться с https://. Незащищённый адрес допустим только для этого компьютера.")
    return Settings(url.rstrip("/"), model, key)


def ask(settings: Settings, system: str, user: str) -> str:
    if len(system) + len(user) > MAX_PROMPT:
        raise AssistantError("Запрос получился слишком большим.")
    headers = {"Authorization": f"Bearer {settings.key}"} if settings.key else {}
    body = {"model": settings.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    try:
        # Redirects are refused: they could take the key and the data to another address.
        response = requests.post(f"{settings.base_url}/chat/completions", json=body, headers=headers,
                                 timeout=(10, settings.timeout), allow_redirects=False)
    except requests.Timeout as error:
        raise AssistantError("Модель не ответила вовремя. Повторите запрос позже.") from error
    except requests.RequestException as error:
        raise AssistantError("Не удалось связаться с сервисом модели. Проверьте адрес и подключение.") from error
    if response.status_code != 200:
        raise AssistantError({
            401: "Сервис не принял ключ. Проверьте SILKWORM_LLM_API_KEY.", 403: "У ключа нет доступа к этой модели.",
            404: "Модель или адрес не найдены. Проверьте SILKWORM_LLM_MODEL и SILKWORM_LLM_BASE_URL.",
            429: "Превышен лимит запросов сервиса. Повторите позже.",
        }.get(response.status_code, f"Сервис модели вернул ошибку {response.status_code}."))
    if len(response.content) > MAX_ANSWER:
        raise AssistantError("Ответ модели слишком большой.")
    try:
        text = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise AssistantError("Сервис ответил в неизвестном формате. Нужен совместимый с OpenAI адрес.") from error
    if not isinstance(text, str) or not text.strip():
        raise AssistantError("Модель вернула пустой ответ.")
    return text
