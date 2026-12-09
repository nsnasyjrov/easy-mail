from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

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

    service.approve_local(preview.operation_id, preview.digest)
    result = service.send(preview.operation_id)

    assert result.state == OperationState.SENT
    assert sender.calls == 1
    with pytest.raises(OutboxError, match="already"):
        service.send(preview.operation_id)
    assert sender.calls == 1


def test_successful_send_releases_all_accounted_memory(tmp_path):
    service, _sender = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    )
    service.approve_local(preview.operation_id, preview.digest)

    service.send(preview.operation_id)

    assert service.pending_draft_count == 0
    assert service._pending_bytes == 0


def test_sender_error_releases_all_accounted_memory(tmp_path):
    class BrokenSender(Sender):
        def send(self, draft: EmailDraft) -> str:
            self.calls += 1
            raise RuntimeError("synthetic sender failure")

    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    service = OutboxService(journal, BrokenSender())
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    )
    service.approve_local(preview.operation_id, preview.digest)

    with pytest.raises(RuntimeError, match="synthetic sender failure"):
        service.send(preview.operation_id)

    assert service.pending_draft_count == 0
    assert service._pending_bytes == 0


def test_confirmation_is_bound_to_exact_draft(tmp_path):
    service, _ = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Original")
    )
    changed = EmailDraft(to=["recipient@example.test"], subject="Report", body="Changed")

    with pytest.raises(OutboxError, match="digest"):
        service.approve_local_draft(preview.operation_id, changed)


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
        service.approve_local_draft(preview.operation_id, second)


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
    op_id = journal.create(
        "a" * 64, datetime.now(UTC) + timedelta(minutes=5), "<prepared@example.test>"
    )
    journal.confirm(op_id)
    journal.claim_send(op_id)

    journal.close()
    restarted = OutboxJournal(journal_path)
    assert restarted.get(op_id).state is OperationState.UNKNOWN
    with pytest.raises(OutboxError):
        restarted.claim_send(op_id)
    restarted.close()


def test_restart_expires_prepared_and_confirmed_memory_only_operations(tmp_path):
    journal_path = tmp_path / "outbox.sqlite3"
    journal = OutboxJournal(journal_path)
    prepared_id = journal.create(
        "d" * 64, datetime.now(UTC) + timedelta(minutes=5), "<prepared@example.test>"
    )
    confirmed_id = journal.create(
        "e" * 64, datetime.now(UTC) + timedelta(minutes=5), "<confirmed@example.test>"
    )
    journal.confirm(confirmed_id)
    journal.close()

    restarted = OutboxJournal(journal_path)
    assert restarted.get(prepared_id).state is OperationState.EXPIRED
    assert restarted.get(confirmed_id).state is OperationState.EXPIRED
    restarted.close()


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
        service.approve_local(preview.operation_id, preview.digest)
    assert sender.calls == 0
    assert service.status(preview.operation_id).state == OperationState.EXPIRED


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
    service.approve_local(preview.operation_id, preview.digest)

    result = service.send(preview.operation_id)

    assert result.state == OperationState.UNKNOWN
    with pytest.raises(OutboxError, match="automatic retry is forbidden"):
        service.send(preview.operation_id)
    assert sender.calls == 1


def test_second_instance_cannot_recover_active_send(tmp_path):
    from easy_mail.storage import OutboxInstanceLocked

    path = tmp_path / "outbox.sqlite3"
    journal = OutboxJournal(path)
    operation_id = journal.create(
        "b" * 64, datetime.now(UTC) + timedelta(minutes=5), "<prepared@example.test>"
    )
    journal.confirm(operation_id)
    journal.claim_send(operation_id)

    with pytest.raises(OutboxInstanceLocked):
        OutboxJournal(path)
    assert journal.get(operation_id).state == OperationState.SENDING
    assert journal.get(operation_id).message_id == "<prepared@example.test>"


def test_memory_caps_and_expiry_cleanup(tmp_path, monkeypatch):
    import easy_mail.storage as storage

    service = OutboxService(
        OutboxJournal(tmp_path / "outbox.sqlite3"), Sender(), max_pending_drafts=1
    )
    draft = EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    preview = service.prepare(draft, expires_in=timedelta(seconds=1))

    with pytest.raises(OutboxError, match="pending draft limit"):
        service.prepare(draft)

    monkeypatch.setattr(
        storage, "_utc_now", lambda: datetime.now(UTC) + timedelta(seconds=2)
    )
    assert service.cleanup_expired() == 1
    assert service.pending_draft_count == 0
    assert service.status(preview.operation_id).state == OperationState.EXPIRED


def test_aggregate_pending_memory_cap_rejects_large_draft(tmp_path):
    service = OutboxService(
        OutboxJournal(tmp_path / "outbox.sqlite3"), Sender(), max_pending_bytes=8
    )

    with pytest.raises(OutboxError, match="memory limit"):
        service.prepare(
            EmailDraft(to=["recipient@example.test"], subject="Report", body="more than eight")
        )


def test_prepare_generates_message_id_and_binds_sender(tmp_path):
    service, _ = make_service(tmp_path)
    draft = EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")

    first = service.prepare(draft, sender_email="first@example.test")
    second = service.prepare(draft, sender_email="second@example.test")

    assert first.message_id
    assert first.message_id != second.message_id
    assert first.digest != second.digest
    assert service.status(first.operation_id).message_id == first.message_id


def test_sqlite_failure_after_smtp_acceptance_keeps_unknown_recovery_identity(
    tmp_path,
):
    service, sender = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    )
    service.approve_local(preview.operation_id, preview.digest)

    service._journal._db.execute(
        "CREATE TRIGGER reject_sent_state BEFORE UPDATE OF state ON send_operations "
        "WHEN NEW.state = 'sent' BEGIN SELECT RAISE(FAIL, 'synthetic sqlite failure'); END"
    )
    with pytest.raises(OutboxError, match="journal completion failed"):
        service.send(preview.operation_id)

    assert sender.calls == 1
    assert service._journal.get(preview.operation_id).state == OperationState.SENDING
    assert service._journal.get(preview.operation_id).message_id == preview.message_id
    assert service.pending_draft_count == 0
    assert service._pending_bytes == 0
    service._journal.close()
    recovered = OutboxJournal(tmp_path / "outbox.sqlite3")
    assert recovered.get(preview.operation_id).state == OperationState.UNKNOWN
    assert recovered.get(preview.operation_id).message_id == preview.message_id
    recovered.close()


def test_concurrent_send_claims_operation_once(tmp_path):
    entered = Event()
    release = Event()

    class SlowSender(Sender):
        def send(self, draft: EmailDraft) -> str:
            self.calls += 1
            entered.set()
            release.wait(timeout=2)
            return draft.message_id or "<accepted@example.test>"

    sender = SlowSender()
    service = OutboxService(OutboxJournal(tmp_path / "outbox.sqlite3"), sender)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    )
    service.approve_local(preview.operation_id, preview.digest)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(service.send, preview.operation_id)
        assert entered.wait(timeout=2)
        second = pool.submit(service.send, preview.operation_id)
        release.set()
        result = first.result(timeout=2)
        with pytest.raises(OutboxError):
            second.result(timeout=2)

    assert result.state == OperationState.SENT
    assert sender.calls == 1


def test_expired_confirmation_at_send_is_persisted(tmp_path, monkeypatch):
    import easy_mail.storage as storage

    service, _sender = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done"),
        expires_in=timedelta(seconds=1),
    )
    service.approve_local(preview.operation_id, preview.digest)
    monkeypatch.setattr(
        storage, "_utc_now", lambda: datetime.now(UTC) + timedelta(seconds=2)
    )
    with pytest.raises(OutboxError, match="expired"):
        service.send(preview.operation_id)
    assert service._journal.get(preview.operation_id).state == OperationState.EXPIRED


def test_terminal_state_cannot_regress(tmp_path):
    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    operation_id = journal.create(
        "c" * 64, datetime.now(UTC) + timedelta(minutes=5), "<prepared@example.test>"
    )
    journal.confirm(operation_id)
    journal.claim_send(operation_id)
    journal.complete(operation_id, "<prepared@example.test>")

    with pytest.raises(OutboxError, match="terminal operation state"):
        journal.fail(operation_id)
    assert journal.get(operation_id).state == OperationState.SENT
