"""
Resilient Gemini API client wrapper for Python with exponential backoff,
jitter, server retryDelay parsing, phone/key sanitization in logs,
and automatic fallback model routing on MODEL_CAPACITY_EXHAUSTED.
"""

import os
import re
import json
import time
import random
import logging
from typing import Dict, Any, Optional, Callable
from dataclasses import dataclass, field
import requests

logger = logging.getLogger(__name__)

# Patterns for sanitization / log redaction
PHONE_PATTERN = re.compile(r'(\+?91[\-\s]?)?[6-9]\d{9}')
API_KEY_PATTERN = re.compile(r'(key=)[^&\s]+|(\bAIza[0-9A-Za-z\-_]{35}\b)', re.IGNORECASE)


def sanitize_sensitive_data(text: str) -> str:
    """
    Redact API keys and Indian mobile numbers from log strings and error messages.
    """
    if not text:
        return ""
    # Redact API keys
    sanitized = API_KEY_PATTERN.sub(r'\1[REDACTED_API_KEY]', str(text))
    # Redact phone numbers
    sanitized = PHONE_PATTERN.sub('[REDACTED_PHONE]', sanitized)
    return sanitized


def get_config_val(key: str, default: str = "") -> str:
    """
    Read setting from Django settings if configured, otherwise os.environ.
    """
    try:
        from django.conf import settings
        if hasattr(settings, key):
            val = getattr(settings, key)
            if val:
                return str(val)
    except Exception:
        pass
    return os.environ.get(key, default)


def parse_delay_string(val: Any) -> Optional[float]:
    """
    Parse a delay representation (e.g., '58s', '60', 45, 12.5) into seconds.
    """
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return max(0.0, float(val))
    s = str(val).strip()
    if s.endswith("s"):
        s = s[:-1].strip()
    try:
        return max(0.0, float(s))
    except (ValueError, TypeError):
        return None


def extract_retry_delay(data: Optional[Dict[str, Any]] = None,
                        headers: Optional[Dict[str, Any]] = None,
                        default: float = 60.0) -> float:
    """
    Extract retryDelay from Google RPC error details or HTTP Retry-After header.
    Defaults to 60.0 seconds if not provided.
    """
    # 1. Check Google RPC RetryInfo in error details
    if isinstance(data, dict):
        error_dict = data.get("error", {})
        details = error_dict.get("details", [])
        if isinstance(details, list):
            for item in details:
                if isinstance(item, dict) and "retryDelay" in item:
                    delay = parse_delay_string(item["retryDelay"])
                    if delay is not None:
                        return delay

    # 2. Check HTTP headers (e.g., Retry-After)
    if headers:
        for header_name in ("retry-after", "Retry-After"):
            if header_name in headers:
                delay = parse_delay_string(headers[header_name])
                if delay is not None:
                    return delay

    return default


def is_capacity_exhausted(data: Optional[Dict[str, Any]], response_text: str = "") -> bool:
    """
    Check if the response indicates MODEL_CAPACITY_EXHAUSTED.
    """
    if isinstance(data, dict):
        error_dict = data.get("error", {})
        details = error_dict.get("details", [])
        if isinstance(details, list):
            for item in details:
                if isinstance(item, dict) and item.get("reason") == "MODEL_CAPACITY_EXHAUSTED":
                    return True
        msg = str(error_dict.get("message", ""))
        if "MODEL_CAPACITY_EXHAUSTED" in msg:
            return True
    if "MODEL_CAPACITY_EXHAUSTED" in response_text:
        return True
    return False


@dataclass
class GeminiResult:
    """
    Result container returned by Gemini client calls.
    Avoids unhandled exceptions crashing the web request after retries.
    """
    success: bool
    text: str = ""
    data: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    status_code: Optional[int] = None
    model_used: str = ""
    attempts: int = 0
    switched_to_fallback: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "text": self.text,
            "data": self.data,
            "error": self.error,
            "status_code": self.status_code,
            "model_used": self.model_used,
            "attempts": self.attempts,
            "switched_to_fallback": self.switched_to_fallback,
        }


class GeminiClient:
    """
    Resilient client wrapper for Gemini API calls.
    """
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: Optional[str] = None,
        primary_model: Optional[str] = None,
        fallback_model: Optional[str] = None,
        max_attempts: int = 5,
        default_retry_delay: float = 60.0,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ):
        self.api_key = api_key or get_config_val("GEMINI_API_KEY", "")
        self.primary_model = primary_model or get_config_val("GEMINI_PRIMARY_MODEL", "gemini-2.5-flash")
        self.fallback_model = fallback_model or get_config_val("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash-lite")
        self.max_attempts = max_attempts
        self.default_retry_delay = default_retry_delay
        self.sleep_fn = sleep_fn or time.sleep

    def generate_content(
        self,
        prompt: str,
        model: Optional[str] = None,
        system_instruction: Optional[str] = None,
        temperature: Optional[float] = None,
        timeout: float = 30.0,
        session: Optional[requests.Session] = None,
        raise_on_error: bool = False,
    ) -> GeminiResult:
        """
        Generate content using Gemini API with retry logic, exponential backoff,
        jitter, and fallback model routing.
        """
        current_model = model or self.primary_model
        fallback_model = self.fallback_model
        switched_to_fallback = False

        payload: Dict[str, Any] = {
            "contents": [
                {
                    "parts": [{"text": prompt}]
                }
            ]
        }
        if system_instruction:
            payload["systemInstruction"] = {
                "parts": [{"text": system_instruction}]
            }
        if temperature is not None:
            payload["generationConfig"] = {
                "temperature": temperature
            }

        http_session = session or requests.Session()
        last_error_msg = ""
        last_status_code = None
        base_delay = self.default_retry_delay

        for attempt in range(1, self.max_attempts + 1):
            url = f"{self.BASE_URL}/{current_model}:generateContent"
            headers = {"Content-Type": "application/json"}
            params = {}
            if self.api_key:
                params["key"] = self.api_key

            try:
                response = http_session.post(
                    url,
                    headers=headers,
                    params=params,
                    json=payload,
                    timeout=timeout,
                )
            except requests.RequestException as exc:
                last_status_code = None
                last_error_msg = sanitize_sensitive_data(str(exc))
                if attempt == self.max_attempts:
                    logger.error(
                        "Gemini API network failure after %d attempts for model %s: %s",
                        self.max_attempts, current_model, last_error_msg
                    )
                    break

                # Exponential backoff with jitter on network exception
                jitter = random.uniform(0.1, 1.0)
                backoff_delay = (base_delay * (2 ** (attempt - 1))) + jitter
                logger.warning(
                    "Gemini API network error on model '%s'. Retrying attempt %d/%d after %0.2fs backoff.",
                    current_model, attempt, self.max_attempts, backoff_delay
                )
                self.sleep_fn(backoff_delay)
                continue

            last_status_code = response.status_code

            # Success
            if response.status_code == 200:
                try:
                    data = response.json()
                except Exception:
                    data = {}
                text = ""
                try:
                    candidates = data.get("candidates", [])
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        text = "".join(part.get("text", "") for part in parts)
                except Exception:
                    text = ""

                return GeminiResult(
                    success=True,
                    text=text,
                    data=data,
                    status_code=200,
                    model_used=current_model,
                    attempts=attempt,
                    switched_to_fallback=switched_to_fallback,
                )

            # Parse response payload safely
            try:
                resp_data = response.json()
            except Exception:
                resp_data = None

            # Handle 503 Service Unavailable and 429 Too Many Requests
            if response.status_code in (503, 429):
                # Check for capacity exhaustion to trigger fallback model
                if is_capacity_exhausted(resp_data, response.text):
                    if fallback_model and current_model != fallback_model:
                        logger.warning(
                            "Primary model '%s' returned MODEL_CAPACITY_EXHAUSTED. Switching to fallback model '%s'.",
                            current_model, fallback_model
                        )
                        current_model = fallback_model
                        switched_to_fallback = True

                # Extract server retryDelay
                server_delay = extract_retry_delay(resp_data, response.headers, default=self.default_retry_delay)
                base_delay = server_delay

                if attempt == self.max_attempts:
                    err_detail = ""
                    if resp_data and "error" in resp_data:
                        err_detail = resp_data["error"].get("message", "")
                    last_error_msg = f"HTTP {response.status_code}: {err_detail or response.text}"
                    last_error_msg = sanitize_sensitive_data(last_error_msg)
                    logger.error(
                        "Gemini API final failure after %d attempts for model %s: %s",
                        self.max_attempts, current_model, last_error_msg
                    )
                    break

                # Calculate exponential backoff and jitter
                # Attempt 1: server_delay + jitter
                # Attempt 2+: (server_delay * 2^(attempt-1)) + jitter
                jitter = random.uniform(0.1, 1.0)
                backoff_delay = (base_delay * (2 ** (attempt - 1))) + jitter

                # Log retry with model name and attempt number ONLY (never log API key or phone numbers)
                logger.warning(
                    "Gemini API returned status %d for model '%s'. Retrying attempt %d/%d after %0.2fs backoff.",
                    response.status_code, current_model, attempt, self.max_attempts, backoff_delay
                )

                self.sleep_fn(backoff_delay)
                continue

            # Other HTTP errors (e.g., 400 Bad Request, 401 Unauthorized, 403 Forbidden)
            # These are non-retryable client errors; return clear error immediately.
            err_detail = ""
            if resp_data and "error" in resp_data:
                err_detail = resp_data["error"].get("message", "")
            last_error_msg = sanitize_sensitive_data(f"HTTP {response.status_code}: {err_detail or response.text}")
            logger.error(
                "Gemini API non-retryable error (status %d) for model '%s': %s",
                response.status_code, current_model, last_error_msg
            )
            break

        # Final failure result
        clean_error = sanitize_sensitive_data(
            last_error_msg or f"Gemini API request failed after {self.max_attempts} attempts."
        )
        result = GeminiResult(
            success=False,
            error=clean_error,
            status_code=last_status_code,
            model_used=current_model,
            attempts=min(attempt, self.max_attempts),
            switched_to_fallback=switched_to_fallback,
        )

        if raise_on_error:
            raise RuntimeError(clean_error)

        return result


def resilient_gemini_call(
    prompt: str,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    fallback_model: Optional[str] = None,
    max_attempts: int = 5,
    sleep_fn: Optional[Callable[[float], None]] = None,
) -> GeminiResult:
    """
    Convenience function to perform a resilient Gemini call.
    """
    client = GeminiClient(
        api_key=api_key,
        primary_model=model,
        fallback_model=fallback_model,
        max_attempts=max_attempts,
        sleep_fn=sleep_fn,
    )
    return client.generate_content(prompt=prompt)
