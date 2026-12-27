from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from easy_mail.outbound_policy import install_policy


@pytest.fixture
def activate_outbound_policy():
    def activate(directory, store):
        policy = {
            "version": 1,
            "senders": ["sender@example.test"],
            "recipients": ["recipient@example.test"],
            "allow_cc": False,
            "allow_bcc": False,
            "max_attachments": 0,
            "max_total_attachment_bytes": 0,
            "content_types": [],
            "max_sends_per_utc_day": 10,
            "expires_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        }
        install_policy(directory / "outbound-policy.json", store, json.dumps(policy).encode())

    return activate
