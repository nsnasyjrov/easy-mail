from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from easy_mail.models import AttachmentInput, EmailDraft
from easy_mail.outbox import DeliveryUnknown, OperationState, OutboxError, OutboxService
from easy_mail.storage import OutboxJournal


class Sender:
    def __init__(self) -> None:
        self.calls = 0

    def send(self, draft: EmailDraft) -> str:
        self.calls += 1
        return "<accepted@example.test>"


def make_service(tmp_path):
    sender = Sender()
    service = OutboxService(OutboxJournal(tmp_path / "outbox.sqlite3"), sender)
    return service, sender


def test_send_requires_confirmation_and_is_single_use(tmp_path):
    service, sender = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    )

    with pytest.raises(OutboxError, match="confirmed"):
        service.send(preview.operation_id)

    service.confirm(preview.operation_id, preview.digest, "I CONFIRM SEND")
    result = service.send(preview.operation_id)

    assert result.state == OperationState.SENT
    assert sender.calls == 1
    with pytest.raises(OutboxError, match="already"):
        service.send(preview.operation_id)
    assert sender.calls == 1


def test_confirmation_is_bound_to_exact_draft(tmp_path):
    service, _ = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Original")
    )
    changed = EmailDraft(to=["recipient@example.test"], subject="Report", body="Changed")

    with pytest.raises(OutboxError, match="digest"):
        service.confirm_draft(preview.operation_id, changed, "I CONFIRM SEND")


def test_attachment_hash_is_part_of_confirmation(tmp_path):
    service, _ = make_service(tmp_path)
    first = EmailDraft(
        to=["recipient@example.test"],
        subject="Report",
        body="Done",
        attachments=[AttachmentInput(filename="report.xlsx", data=b"first")],
    )
    second = first.model_copy(
        update={"attachments": [AttachmentInput(filename="report.xlsx", data=b"second")]}
    )
    preview = service.prepare(first)

    with pytest.raises(OutboxError, match="digest"):
        service.confirm_draft(preview.operation_id, second, "I CONFIRM SEND")


def test_preview_shows_all_recipients_and_thread_headers(tmp_path):
    service, _ = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(
            to=["to@example.test"],
            cc=["cc@example.test"],
            bcc=["bcc@example.test"],
            subject="Re: report",
            body="Reply",
            in_reply_to="<parent@example.test>",
            references=["<root@example.test>"],
        ),
        sender_email="sender@example.test",
    )

    assert preview.from_address == "sender@example.test"
    assert preview.to == ["to@example.test"]
    assert preview.cc == ["cc@example.test"]
    assert preview.bcc == ["bcc@example.test"]
    assert preview.in_reply_to == "<parent@example.test>"
    assert preview.references == ["<root@example.test>"]


def test_restart_never_replays_an_inflight_send(tmp_path):
    journal_path = tmp_path / "outbox.sqlite3"
    journal = OutboxJournal(journal_path)
    op_id = journal.create("a" * 64, datetime.now(UTC) + timedelta(minutes=5))
    journal.confirm(op_id)
    journal.claim_send(op_id)

    restarted = OutboxJournal(journal_path)

    assert restarted.get(op_id).state is OperationState.UNKNOWN
    with pytest.raises(OutboxError):
        restarted.claim_send(op_id)


def test_expired_confirmation_cannot_be_used(tmp_path, monkeypatch):
    import easy_mail.storage as storage

    service, sender = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done"),
        expires_in=timedelta(seconds=1),
    )
    monkeypatch.setattr(
        storage,
        "_utc_now",
        lambda: datetime.now(UTC) + timedelta(seconds=2),
    )
    with pytest.raises(OutboxError, match="expired"):
        service.confirm(preview.operation_id, preview.digest, "I CONFIRM SEND")
    assert sender.calls == 0


def test_unknown_smtp_result_is_never_retried(tmp_path):
    class UncertainSender(Sender):
        def send(self, draft: EmailDraft) -> str:
            self.calls += 1
            raise DeliveryUnknown

    sender = UncertainSender()
    service = OutboxService(OutboxJournal(tmp_path / "outbox.sqlite3"), sender)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    )
    service.confirm(preview.operation_id, preview.digest, "I CONFIRM SEND")

    result = service.send(preview.operation_id)

    assert result.state == OperationState.UNKNOWN
    with pytest.raises(OutboxError, match="automatic retry is forbidden"):
        service.send(preview.operation_id)
    assert sender.calls == 1


def test_concurrent_process_claim_is_single_use(tmp_path):
    path = tmp_path / "outbox.sqlite3"
    first = OutboxJournal(path)
    second = OutboxJournal(path)
    operation_id = first.create("b" * 64, datetime.now(UTC) + timedelta(minutes=5))
    first.confirm(operation_id)

    def claim(journal):
        try:
            journal.claim_send(operation_id)
            return "claimed"
        except OutboxError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, (first, second)))

    assert sorted(results) == ["claimed", "rejected"]
