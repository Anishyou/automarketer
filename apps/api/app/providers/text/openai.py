"""OpenAITextProvider: Chat Completions with a strict JSON schema response format."""

import base64

import openai
from openai.lib._pydantic import to_strict_json_schema
from openai.types.chat import ChatCompletionContentPartParam
from pydantic import BaseModel

from app.providers.text.base import ProviderError, TextCompletion, TextProvider


class OpenAITextProvider(TextProvider):
    def __init__(self, client: openai.AsyncOpenAI) -> None:
        self.client = client

    async def complete_json(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        output: type[BaseModel],
        image: bytes | None = None,
    ) -> TextCompletion:
        content: str | list[ChatCompletionContentPartParam] = prompt
        if image is not None:
            url = f"data:image/jpeg;base64,{base64.b64encode(image).decode()}"
            content = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": url}},
            ]
        # from None throughout: the SDK error carries the response body and request.
        try:
            response = await self.client.chat.completions.create(
                model=model,
                reasoning_effort="low",  # the default (medium) can outlast the client's timeout
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": content},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": output.__name__,
                        "schema": to_strict_json_schema(output),
                        "strict": True,
                    },
                },
            )
        except openai.APITimeoutError:  # a subclass of APIConnectionError, so checked first
            raise ProviderError("timeout", retryable=True) from None
        except openai.APIConnectionError:
            raise ProviderError("connection", retryable=True) from None
        except openai.APIStatusError as exc:
            status = exc.status_code
            raise ProviderError(
                f"http_{status}", retryable=status == 429 or status >= 500
            ) from None
        usage = response.usage
        return TextCompletion(
            response.choices[0].message.content or "",
            usage.prompt_tokens if usage else 0,
            usage.completion_tokens if usage else 0,
        )
