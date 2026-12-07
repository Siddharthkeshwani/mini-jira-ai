import httpx

from .config import Settings


class ProviderResponseError(Exception):
    """The provider returned no usable text."""


async def generate_reply(client: httpx.AsyncClient, settings: Settings, prompt: str) -> str:
    endpoint = f"{str(settings.llm_base_url).rstrip('/')}/chat/completions"
    headers = {}
    if settings.llm_api_key is not None:
        headers["Authorization"] = f"Bearer {settings.llm_api_key.get_secret_value()}"

    response = await client.post(
        endpoint,
        headers=headers,
        json={
            "model": settings.llm_model,
            "messages": [{"role": "user", "content": prompt}],
        },
    )
    response.raise_for_status()

    try:
        text = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ProviderResponseError from exc

    if not isinstance(text, str) or not text.strip():
        raise ProviderResponseError
    return text
