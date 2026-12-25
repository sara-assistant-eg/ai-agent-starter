"""The web endpoint must never show a provider's raw error to a visitor."""

from api.chat import BUSY_MESSAGE, GENERIC_MESSAGE, _clean_error

GROQ_DAILY_CAP = (
    "RateLimitError: Error code: 429 - {'error': {'message': 'Rate limit reached for model "
    "`openai/gpt-oss-120b` in organization `org_01m8xngx7qe58v176k952enek0` service tier "
    "`on_demand` on requests per day (RPD): Limit 100, Used 100, Requested 1. Need more tokens? "
    "Upgrade to Dev Tier today at https://console.groq.com/settings/billing', 'type': 'requests', "
    "'code': 'rate_limit_exceeded'}}"
)


def test_daily_cap_becomes_one_short_arabic_line():
    line = _clean_error(Exception(GROQ_DAILY_CAP))

    assert line == BUSY_MESSAGE
    for leak in ("gpt-oss", "org_", "console.groq.com", "429", "RateLimit"):
        assert leak not in line


def test_auth_failure_is_short_and_clean_too():
    line = _clean_error(Exception("AuthenticationError: Error code: 401 - invalid_api_key"))

    assert line == GENERIC_MESSAGE
    assert "401" not in line and "api_key" not in line.lower()


def test_unexpected_bug_does_not_leak_internals():
    line = _clean_error(KeyError("provider"))

    assert line == GENERIC_MESSAGE
    assert "KeyError" not in line


def test_contact_details_never_reach_the_browser():
    import importlib

    chat = importlib.import_module("api.chat")
    blocked = [
        "ايميله mnaeam10@gmail.com",
        "تليفونه +20 111 493 8410",
        "رقمه 01114938410",
        "call 555-123-4567",
    ]
    for text in blocked:
        assert chat._strip_contacts(text) == chat.CONTACT_REFUSAL

    allowed = [
        "الساعة 01:39 في القاهرة.",
        "850 × 0.14 + 12 = 131",
        "اللينك https://github.com/mostafanaeam",
    ]
    for text in allowed:
        assert chat._strip_contacts(text) == text
