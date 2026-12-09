from __future__ import annotations

import pytest

from easy_mail.gateway import _append_reference, _extract_email, _parse_yandex_message


def test_reply_uses_explicit_top_level_headers_and_reply_to():
    message = _parse_yandex_message(
        {
            "from": {"email": "author@example.test"},
            "reply_to": {"email": "replies@example.test"},
            "subject": "Quarterly report",
            "message_id": "<message@example.test>",
            "references": ["<root@example.test>"],
        }
    )

    assert message["from"] == "author@example.test"
    assert message["reply_to"] == "replies@example.test"
    assert _append_reference(message["references"], message["message_id"]) == [
        "<root@example.test>",
        "<message@example.test>",
    ]


def test_reply_rejects_recursive_untrusted_header_lookalikes():
    with pytest.raises(ValueError, match="lacks a sender"):
        _parse_yandex_message(
            {
                "attachments": [{"from": "attacker@example.test", "subject": "spoof"}],
                "metadata": {"message_id": "<forged@example.test>"},
            }
        )


def test_reply_rejects_missing_message_id():
    with pytest.raises(ValueError, match="Message-ID"):
        _parse_yandex_message(
            {"from": "author@example.test", "subject": "Report"}
        )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("sender@example.test", "sender@example.test"),
        ('"Doe, Jane" <jane@example.test>', "jane@example.test"),
    ],
)
def test_extract_email_parses_one_complete_mailbox(value, expected):
    assert _extract_email(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "first@example.test, second@example.test",
        "attacker@example.test garbage",
        "display name only",
    ],
)
def test_extract_email_rejects_ambiguous_or_malformed_mailboxes(value):
    with pytest.raises(ValueError, match="single valid email address"):
        _extract_email(value)
