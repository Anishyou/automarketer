"""AnthropicTextProvider: the Messages API with a JSON schema output format."""

import base64

import anthropic
from anthropic.types import ImageBlockParam, TextBlockParam
from pydantic import BaseModel

from app.providers.text.base import ProviderError, TextCompletion, TextProvider

MAX_TOKENS = 16_000  # thinking counts too


class AnthropicTextProvider(TextProvider):
    def __init__(self, client: anthropic.AsyncAnthropic) -> None:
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
        content: list[TextBlockParam | ImageBlockParam] = [{"type": "text", "text": prompt}]
        if image is not None:
            data = base64.b64encode(image).decode()
            content.insert(
                0,
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/jpeg", "data": data},
                },
            )
        # from None throughout: the SDK error carries the response body and request.
        try:
            response = await self.client.messages.create(
                model=model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": content}],
                output_config={
                    "effort": "low",  # as with OpenAI: more can outlast the client's timeout
                    "format": {"type": "json_schema", "schema": anthropic.transform_schema(output)},
                },
            )
        except anthropic.APITimeoutError:  # a subclass of APIConnectionError, so checked first
            raise ProviderError("timeout", retryable=True) from None
        except anthropic.APIConnectionError:
            raise ProviderError("connection", retryable=True) from None
        except anthropic.APIStatusError as exc:
            status = exc.status_code
            raise ProviderError(
                f"http_{status}", retryable=status == 429 or status >= 500
            ) from None
        except anthropic.APIError:  # an answer the SDK can't read
            raise ProviderError("invalid_response", retryable=True) from None
        if response.stop_reason == "refusal":
            # Not an outage, but another model may well write it.
            raise ProviderError(
                "refused",
                retryable=True,
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
            )
        # Any other early stop (max_tokens, schema_enforcement_failed) is billed and leaves no
        # usable text: the registry sees invalid output, records the cost and asks once more.
        texts = [b.text for b in response.content if b.type == "text"]
        usable = response.stop_reason == "end_turn" and texts
        return TextCompletion(
            texts[-1] if usable else "", response.usage.input_tokens, response.usage.output_tokens
        )
