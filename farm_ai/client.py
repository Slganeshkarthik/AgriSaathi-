import logging
from urllib.parse import urlsplit

from httpx import Client, Timeout
from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError, OpenAI


class AIError(Exception):
    def __init__(self, message, status, code):
        super().__init__(message)
        self.status = status
        self.code = code


class LocalModel:
    def __init__(self, config):
        self.model = config["LM_STUDIO_MODEL"]
        base_url = config["LM_STUDIO_BASE_URL"]
        token = config["LM_STUDIO_API_KEY"]
        try:
            url = urlsplit(base_url)
            self.timeout = float(config["AI_REQUEST_TIMEOUT"])
            valid = (
                url.scheme in ("http", "https") and url.hostname in ("127.0.0.1", "localhost", "::1")
                and not (url.username or url.password or url.query or url.fragment)
                and url.path.rstrip("/") == "/v1" and (url.port is None or url.port > 0)
                and 1 <= self.timeout <= 600
            )
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise AIError("Check the local LM Studio URL and timeout settings.", 503, "invalid_configuration")
        self.sdk = OpenAI(
            base_url=base_url, api_key=token or "local-loopback", max_retries=0,
            timeout=Timeout(self.timeout, connect=min(5, self.timeout)),
            http_client=Client(trust_env=False, follow_redirects=False),
        )

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.sdk.close()

    def call(self, operation, **kwargs):
        try:
            return operation(**kwargs)
        except APITimeoutError:
            raise AIError("LM Studio took too long to respond.", 504, "upstream_timeout") from None
        except APIConnectionError:
            raise AIError("LM Studio is unavailable. Check that its local server is running.", 503,
                          "upstream_unreachable") from None
        except APIStatusError as error:
            if error.status_code in (401, 403):
                raise AIError("LM Studio rejected its server token.", 502, "upstream_authentication") from None
            raise AIError("LM Studio could not process the request.", 502, "upstream_rejected") from None
        except APIError:
            raise AIError("LM Studio returned an invalid response.", 502, "upstream_response") from None

    def models(self):
        page = self.call(self.sdk.with_options(timeout=min(5, self.timeout)).models.list)
        data = getattr(page, "data", None)
        if not isinstance(data, list):
            raise AIError("LM Studio returned an invalid model list.", 502, "invalid_models")
        return sorted({model.id for model in data if isinstance(getattr(model, "id", None), str) and model.id})

    def selected_model(self):
        if not self.model:
            raise AIError("Select a model in the backend configuration.", 503, "model_not_configured")
        models = self.models()
        if not models:
            raise AIError("LM Studio reports no available models.", 503, "no_models")
        if self.model not in models:
            raise AIError("The configured model ID is unavailable in LM Studio.", 503, "model_unavailable")
        return self.model

    def complete(self, messages, *, max_tokens=1200, schema=None):
        options = {}
        if schema:
            options["response_format"] = {
                "type": "json_schema", "json_schema": {"name": "farm_intent", "strict": True, "schema": schema},
            }
        response = self.call(
            self.sdk.chat.completions.create, model=self.model, messages=messages, max_tokens=max_tokens,
            temperature=0 if schema else 0.2, **options,
        )
        choices = getattr(response, "choices", None)
        message = getattr(choices[0], "message", None) if choices else None
        content = getattr(message, "content", None)
        if not isinstance(content, str) or not content.strip():
            raise AIError("The model returned an empty answer. Try a shorter request.", 502, "empty_response")
        return content.strip()


def quiet_sdk_logging():
    # The SDK's verbose modes can include request bodies. Log only app-controlled error codes.
    for namespace in ("openai", "httpx", "httpcore"):
        logger = logging.getLogger(namespace)
        logger.setLevel(logging.CRITICAL)
        logger.propagate = False
