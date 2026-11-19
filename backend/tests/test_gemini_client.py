"""
Tests for resilient Gemini API client wrapper.
Verifies HTTP 503 and 429 retry handling, exponential backoff with jitter,
retryDelay parsing, model fallback on MODEL_CAPACITY_EXHAUSTED,
sanitization of keys/phone numbers in logs, and graceful error handling.
"""

import json
import logging
import pytest
from unittest.mock import MagicMock, patch
import requests

from common.gemini_client import (
    GeminiClient,
    GeminiResult,
    resilient_gemini_call,
    sanitize_sensitive_data,
    extract_retry_delay,
    is_capacity_exhausted,
)
from django.conf import settings


def create_mock_response(status_code: int, json_data: dict, headers: dict = None):
    response = requests.Response()
    response.status_code = status_code
    response._content = json.dumps(json_data).encode("utf-8")
    response.headers = headers or {"Content-Type": "application/json"}
    return response


@pytest.fixture
def mock_sleep():
    recorded_delays = []
    def _fake_sleep(seconds: float):
        recorded_delays.append(seconds)
    _fake_sleep.delays = recorded_delays
    return _fake_sleep


def test_extract_retry_delay_from_rpc_details():
    data = {
        "error": {
            "code": 503,
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                    "reason": "MODEL_CAPACITY_EXHAUSTED"
                },
                {
                    "@type": "type.googleapis.com/google.rpc.RetryInfo",
                    "retryDelay": "58s"
                }
            ]
        }
    }
    delay = extract_retry_delay(data=data, headers={}, default=60.0)
    assert delay == 58.0


def test_extract_retry_delay_from_headers():
    delay = extract_retry_delay(data={}, headers={"Retry-After": "45"}, default=60.0)
    assert delay == 45.0


def test_extract_retry_delay_default_fallback():
    delay = extract_retry_delay(data={}, headers={}, default=60.0)
    assert delay == 60.0


def test_is_capacity_exhausted_detection():
    data_with_reason = {
        "error": {
            "details": [{"reason": "MODEL_CAPACITY_EXHAUSTED"}]
        }
    }
    assert is_capacity_exhausted(data_with_reason) is True

    data_without_reason = {
        "error": {
            "details": [{"reason": "RATE_LIMIT_EXCEEDED"}]
        }
    }
    assert is_capacity_exhausted(data_without_reason) is False

    # Detection via message string
    data_in_msg = {
        "error": {"message": "Resource unavailable: MODEL_CAPACITY_EXHAUSTED"}
    }
    assert is_capacity_exhausted(data_in_msg) is True


def test_sanitize_sensitive_data():
    raw = "Failed for key=AIzaSyD1234567890abcdefghijklmnopqr and phone 9876543210 with +919876543210"
    cleaned = sanitize_sensitive_data(raw)
    assert "9876543210" not in cleaned
    assert "AIzaSyD" not in cleaned
    assert "[REDACTED_PHONE]" in cleaned
    assert "[REDACTED_API_KEY]" in cleaned


def test_503_retry_count_and_exponential_backoff(mock_sleep):
    """
    Verify client retries up to 5 times on 503, applies exponential backoff,
    and returns a clean error result instead of crashing.
    """
    mock_session = MagicMock()
    error_payload = {
        "error": {
            "code": 503,
            "message": "Service Temporarily Unavailable",
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.RetryInfo",
                    "retryDelay": "10s"
                }
            ]
        }
    }
    mock_session.post.return_value = create_mock_response(503, error_payload)

    client = GeminiClient(
        primary_model="gemini-2.5-flash",
        max_attempts=5,
        default_retry_delay=10.0,
        sleep_fn=mock_sleep,
    )

    result = client.generate_content("Hello Gemini", session=mock_session)

    # Must make exactly 5 attempts
    assert mock_session.post.call_count == 5
    assert result.success is False
    assert result.status_code == 503
    assert result.attempts == 5
    assert "HTTP 503" in result.error
    assert not result.switched_to_fallback

    # Must have slept 4 times (between the 5 attempts)
    assert len(mock_sleep.delays) == 4
    # Attempt 1 -> 2: ~10s + jitter
    assert 10.0 <= mock_sleep.delays[0] <= 11.5
    # Attempt 2 -> 3: ~20s + jitter (10 * 2^1)
    assert 20.0 <= mock_sleep.delays[1] <= 21.5
    # Attempt 3 -> 4: ~40s + jitter (10 * 2^2)
    assert 40.0 <= mock_sleep.delays[2] <= 41.5
    # Attempt 4 -> 5: ~80s + jitter (10 * 2^3)
    assert 80.0 <= mock_sleep.delays[3] <= 81.5


def test_model_capacity_exhausted_triggers_fallback_model(mock_sleep):
    """
    Verify that when primary model returns MODEL_CAPACITY_EXHAUSTED,
    the client switches to GEMINI_FALLBACK_MODEL and successfully retries.
    """
    mock_session = MagicMock()

    capacity_error_payload = {
        "error": {
            "code": 503,
            "message": "No capacity available for model gemini-3.8-flash-medium on the server",
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                    "reason": "MODEL_CAPACITY_EXHAUSTED",
                    "metadata": {"model": "gemini-3.8-flash-medium"}
                },
                {
                    "@type": "type.googleapis.com/google.rpc.RetryInfo",
                    "retryDelay": "2s"
                }
            ]
        }
    }

    success_payload = {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": "Hello from fallback model!"}]
                }
            }
        ]
    }

    # Attempt 1 returns 503 capacity exhausted; Attempt 2 returns 200 OK
    resp_503 = create_mock_response(503, capacity_error_payload)
    resp_200 = create_mock_response(200, success_payload)
    mock_session.post.side_effect = [resp_503, resp_200]

    client = GeminiClient(
        primary_model="gemini-3.8-flash-medium",
        fallback_model="gemini-2.5-flash-lite",
        max_attempts=5,
        sleep_fn=mock_sleep,
    )

    result = client.generate_content("Summarize daily sales", session=mock_session)

    assert result.success is True
    assert result.text == "Hello from fallback model!"
    assert result.model_used == "gemini-2.5-flash-lite"
    assert result.switched_to_fallback is True
    assert result.attempts == 2

    # Check that first call was made to primary model and second to fallback model
    assert mock_session.post.call_count == 2
    first_call_url = mock_session.post.call_args_list[0][0][0]
    second_call_url = mock_session.post.call_args_list[1][0][0]
    assert "gemini-3.8-flash-medium:generateContent" in first_call_url
    assert "gemini-2.5-flash-lite:generateContent" in second_call_url


def test_429_retry_and_eventual_success(mock_sleep):
    """
    Verify 429 Too Many Requests is retried and succeeds when server clears.
    """
    mock_session = MagicMock()
    resp_429 = create_mock_response(429, {"error": {"code": 429, "message": "Resource Exhausted"}}, headers={"Retry-After": "1"})
    resp_200 = create_mock_response(200, {"candidates": [{"content": {"parts": [{"text": "Success on retry"}]}}]})

    mock_session.post.side_effect = [resp_429, resp_429, resp_200]

    client = GeminiClient(
        primary_model="gemini-2.5-flash",
        max_attempts=5,
        default_retry_delay=1.0,
        sleep_fn=mock_sleep,
    )

    result = client.generate_content("Test 429", session=mock_session)
    assert result.success is True
    assert result.text == "Success on retry"
    assert result.attempts == 3
    assert len(mock_sleep.delays) == 2


def test_no_sensitive_data_in_retry_logs(mock_sleep, caplog):
    """
    Verify that retries log the model name and attempt number,
    but NEVER log API keys or user phone numbers.
    """
    mock_session = MagicMock()
    mock_session.post.return_value = create_mock_response(503, {
        "error": {
            "code": 503,
            "message": "Service unavailable for phone 9876543210 and key=AIzaSyD1234567890abcdefghijklmnopqr",
            "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "1s"}]
        }
    })

    client = GeminiClient(
        api_key="AIzaSyD1234567890abcdefghijklmnopqr",
        primary_model="gemini-test-model",
        max_attempts=3,
        default_retry_delay=1.0,
        sleep_fn=mock_sleep,
    )

    with caplog.at_level(logging.WARNING):
        result = client.generate_content("Customer 9876543210 bill inquiry", session=mock_session)

    assert result.success is False

    # Check caplog records
    log_text = caplog.text
    assert "gemini-test-model" in log_text
    assert "Retrying attempt 1/3" in log_text
    assert "Retrying attempt 2/3" in log_text

    # MUST NEVER LOG API KEY OR PHONE NUMBERS
    assert "9876543210" not in log_text
    assert "AIzaSyD" not in log_text


def test_env_fallback_model_setting():
    """
    Verify GEMINI_FALLBACK_MODEL from settings is picked up by default.
    """
    client = GeminiClient()
    assert client.fallback_model == settings.GEMINI_FALLBACK_MODEL
    assert client.fallback_model == "gemini-2.5-flash-lite"
