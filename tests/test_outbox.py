from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest
from synthetic_outbox import synthetic_outbox_service as OutboxService

from easy_mail.models import AttachmentInput, EmailDraft
from easy_mail.outbox import DeliveryUnknown, OperationState, OutboxError
from easy_mail.protected_payload import ProtectedPayloadStore
from easy_mail.smtp import PreparedSmtpMessage
from easy_mail.storage import OutboxJournal


class Sender:
    def __init__(self) -> None:
        self.calls = 0

    def send(self, draft: EmailDraft) -> str:
        self.calls += 1
        return draft.message_id or "<accepted@example.test>"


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
    repeated = service.send(preview.operation_id)
    assert repeated.state == OperationState.SMTP_ACCEPTED
    assert sender.calls == 1


def test_sent_archive_retry_never_resubmits_smtp(tmp_path):
    raw = b"Message-ID: <archive-test@example.test>\r\n\r\nbody\r\n"

    class PreparedSender(Sender):
        def prepare_message(self, draft):
            return PreparedSmtpMessage(
                message_id=draft.message_id,
                mime_bytes=raw.replace(b"<archive-test@example.test>", draft.message_id.encode()),
                mime_sha256=hashlib.sha256(
                    raw.replace(b"<archive-test@example.test>", draft.message_id.encode())
                ).hexdigest(),
            )

        def send_prepared(self, draft, prepared):
            self.calls += 1
            return prepared.message_id

    class Archiver:
        fail = True
        calls = 0
        append_allowed: list[bool] = []

        def verify_authorization(self):
            return "Sent Items"

        def append_and_verify(self, mime_bytes, *, message_id, attachments, append_if_missing=True):
            self.calls += 1
            self.append_allowed.append(append_if_missing)
            if self.fail:
                raise RuntimeError("synthetic IMAP unavailable")

    sender = PreparedSender()
    archiver = Archiver()
    payloads = ProtectedPayloadStore(
        tmp_path / "mime",
        protector=type(
            "Cipher",
            (),
            {
                "protect": lambda self, value: b"encrypted:" + value,
                "unprotect": lambda self, value: value.removeprefix(b"encrypted:"),
            },
        )(),
    )
    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    service = OutboxService(journal, sender, sent_archiver=archiver, protected_payloads=payloads)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    )
    sender.prepared_id = preview.message_id
    service.approve_local(preview.operation_id, preview.digest)

    pending = service.send(preview.operation_id)
    assert pending.state == OperationState.SENT_COPY_PENDING
    assert sender.calls == 1
    assert payloads.get(preview.operation_id)

    journal.close()
    service = OutboxService(
        OutboxJournal(tmp_path / "outbox.sqlite3"),
        sender,
        sent_archiver=archiver,
        protected_payloads=payloads,
    )
    archiver.fail = False
    verified = service.verify_sent_copy(preview.operation_id)
    assert verified.state == OperationState.SENT_COPY_VERIFIED
    assert sender.calls == 1
    assert archiver.calls == 2
    assert archiver.append_allowed == [True, False]
    with pytest.raises(RuntimeError, match="unavailable"):
        payloads.get(preview.operation_id)
    assert sender.calls == 1


def test_imap_preflight_failure_blocks_smtp_before_claim(tmp_path):
    raw = b"Message-ID: <preflight@example.test>\r\n\r\nbody\r\n"

    class PreparedSender(Sender):
        def prepare_message(self, draft):
            return PreparedSmtpMessage(
                draft.message_id,
                raw.replace(b"<preflight@example.test>", draft.message_id.encode()),
                hashlib.sha256(
                    raw.replace(b"<preflight@example.test>", draft.message_id.encode())
                ).hexdigest(),
            )

        def send_prepared(self, draft, prepared):
            self.calls += 1
            return prepared.message_id

    class UnavailableImap:
        def verify_authorization(self):
            raise RuntimeError("synthetic IMAP authorization unavailable")

    sender = PreparedSender()
    payloads = ProtectedPayloadStore(
        tmp_path / "mime",
        protector=type(
            "Cipher",
            (),
            {
                "protect": lambda self, value: b"encrypted:" + value,
                "unprotect": lambda self, value: value.removeprefix(b"encrypted:"),
            },
        )(),
    )
    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    service = OutboxService(
        journal, sender, sent_archiver=UnavailableImap(), protected_payloads=payloads
    )
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    )
    service.approve_local(preview.operation_id, preview.digest)

    with pytest.raises(RuntimeError, match="IMAP authorization unavailable"):
        service.send(preview.operation_id)
    assert sender.calls == 0
    assert journal.get(preview.operation_id).state is OperationState.CONFIRMED


@pytest.mark.parametrize(
    "state",
    [
        OperationState.SENDING,
        OperationState.SMTP_ACCEPTED,
        OperationState.FAILED,
        OperationState.UNKNOWN,
        OperationState.EXPIRED,
        OperationState.CANCELLED,
        OperationState.SUPERSEDED,
        OperationState.PAYLOAD_LOST,
    ],
)
def test_repeated_send_returns_existing_state_without_invoking_sender(tmp_path, state):
    service, sender = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    )
    service._journal._db.execute(
        "UPDATE send_operations SET state = ? WHERE operation_id = ?",
        (state.value, preview.operation_id),
    )

    result = service.send(preview.operation_id)

    assert result.operation_id == preview.operation_id
    assert result.state == state
    assert sender.calls == 0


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


def test_restart_marks_prepared_and_confirmed_memory_only_operations_payload_lost(tmp_path):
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
    assert restarted.get(prepared_id).state is OperationState.PAYLOAD_LOST
    assert restarted.get(confirmed_id).state is OperationState.PAYLOAD_LOST
    restarted.close()


def test_send_after_restart_rejects_lost_payload_without_calling_smtp(tmp_path):
    journal_path = tmp_path / "outbox.sqlite3"
    journal = OutboxJournal(journal_path)
    sender = Sender()
    service = OutboxService(journal, sender)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    )
    service.approve_local(preview.operation_id, preview.digest)
    journal.close()

    restarted_journal = OutboxJournal(journal_path)
    restarted = OutboxService(restarted_journal, sender)
    assert restarted.status(preview.operation_id).state == OperationState.PAYLOAD_LOST
    result = restarted.send(preview.operation_id)
    assert result.state == OperationState.PAYLOAD_LOST
    assert sender.calls == 0
    restarted_journal.close()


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
    assert result.message_id == preview.message_id
    repeated = service.send(preview.operation_id)
    assert repeated.state == OperationState.UNKNOWN
    assert sender.calls == 1


def test_unknown_blocks_new_operation_until_local_reconciliation(tmp_path):
    class UncertainOnceSender(Sender):
        uncertain = True

        def send(self, draft: EmailDraft) -> str:
            self.calls += 1
            if self.uncertain:
                self.uncertain = False
                raise DeliveryUnknown
            return draft.message_id or "<accepted@example.test>"

    sender = UncertainOnceSender()
    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    service = OutboxService(journal, sender)
    first = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="First", body="First body")
    )
    service.approve_local(first.operation_id, first.digest)
    assert service.send(first.operation_id).state == OperationState.UNKNOWN

    second = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Second", body="Second body")
    )
    service.approve_local(second.operation_id, second.digest)
    with pytest.raises(OutboxError, match="unresolved SMTP"):
        service.send(second.operation_id)
    assert sender.calls == 1

    service.reconcile_unknown(first.operation_id, outcome="not_found")
    assert service.status(first.operation_id).state == OperationState.UNKNOWN
    result = service.send(second.operation_id)
    assert result.state == OperationState.SMTP_ACCEPTED
    repeated = service.send(first.operation_id)
    assert repeated.state == OperationState.UNKNOWN
    assert sender.calls == 2
    journal.close()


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


def test_smtp_message_id_mismatch_is_unknown_and_keeps_prepared_identity(tmp_path):
    class MismatchingSender(Sender):
        def send(self, draft: EmailDraft) -> str:
            self.calls += 1
            return "<different@example.test>"

    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    sender = MismatchingSender()
    service = OutboxService(journal, sender)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body")
    )
    service.approve_local(preview.operation_id, preview.digest)

    result = service.send(preview.operation_id)

    assert result.state == OperationState.UNKNOWN
    assert service.status(preview.operation_id).message_id == preview.message_id
    assert sender.calls == 1


def test_prepare_idempotency_replays_same_operation_and_rejects_changed_payload(tmp_path):
    service, _sender = make_service(tmp_path)
    draft = EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")

    first = service.prepare(draft, request_key="prepare-1")
    replay = service.prepare(draft, request_key="prepare-1")

    assert replay.operation_id == first.operation_id
    assert replay.message_id == first.message_id
    with pytest.raises(OutboxError, match="idempotency key.*different payload"):
        service.prepare(draft.model_copy(update={"body": "changed"}), request_key="prepare-1")


def test_prepare_idempotency_retry_after_restart_never_creates_replacement(tmp_path):
    path = tmp_path / "outbox.sqlite3"
    journal = OutboxJournal(path)
    service = OutboxService(journal, Sender())
    draft = EmailDraft(to=["recipient@example.test"], subject="Report", body="Done")
    first = service.prepare(draft, request_key="prepare-restart")
    journal.close()

    restarted_journal = OutboxJournal(path)
    restarted = OutboxService(restarted_journal, Sender())
    with pytest.raises(OutboxError, match="payload_lost") as error:
        restarted.prepare(draft, request_key="prepare-restart")
    assert first.operation_id in str(error.value)
    assert restarted_journal.count_operations() == 1
    restarted_journal.close()


def test_update_supersedes_approved_operation_and_is_idempotent(tmp_path):
    service, _sender = make_service(tmp_path)
    original = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Draft"),
        sender_email="sender@example.test",
        request_key="prepare-update",
    )
    service.approve_local(original.operation_id, original.digest)

    updated = service.update_draft(
        original.operation_id,
        expected_revision=1,
        changes={"body": "Final"},
        request_key="update-1",
    )
    replay = service.update_draft(
        original.operation_id,
        expected_revision=1,
        changes={"body": "Final"},
        request_key="update-1",
    )

    assert updated.operation_id != original.operation_id
    assert updated.revision == 2
    assert updated.body == "Final"
    assert replay.operation_id == updated.operation_id
    assert service.status(original.operation_id).state == OperationState.SUPERSEDED
    with pytest.raises(OutboxError, match="different payload"):
        service.update_draft(
            original.operation_id,
            expected_revision=1,
            changes={"body": "Other"},
            request_key="update-1",
        )
    with pytest.raises(OutboxError):
        service.approve_local(original.operation_id, original.digest)


def test_update_rejects_stale_expected_revision(tmp_path):
    service, _sender = make_service(tmp_path)
    original = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Draft")
    )
    replacement = service.update_draft(
        original.operation_id,
        expected_revision=1,
        changes={"body": "Changed"},
        request_key="update-stale-1",
    )
    with pytest.raises(OutboxError, match="stale"):
        service.update_draft(
            original.operation_id,
            expected_revision=1,
            changes={"body": "Overwrite"},
            request_key="update-stale-2",
        )
    assert service.status(replacement.operation_id).state == OperationState.PREPARED


def test_add_attachment_creates_new_operation_and_keeps_exact_bytes(tmp_path):
    import hashlib

    service, _sender = make_service(tmp_path)
    first = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body"),
        sender_email="sender@example.test",
        request_key="attachment-prepare",
    )
    payload = b"synthetic-workbook-bytes"
    attachment = AttachmentInput(
        filename="synthetic.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        data=payload,
    )

    second = service.add_attachment(
        first.operation_id,
        expected_revision=1,
        attachment=attachment,
        request_key="attachment-1",
    )
    replay = service.add_attachment(
        first.operation_id,
        expected_revision=1,
        attachment=attachment,
        request_key="attachment-1",
    )

    assert second.operation_id != first.operation_id
    assert second.revision == 2
    assert replay.operation_id == second.operation_id
    assert second.attachment_details[0].size_bytes == len(payload)
    assert second.attachment_details[0].sha256 == hashlib.sha256(payload).hexdigest()
    metadata, exact = service.attachment_content(second.operation_id, 0)
    assert exact == payload
    assert metadata.sha256 == second.attachment_details[0].sha256


def test_cancel_is_terminal_and_cannot_be_approved_or_sent(tmp_path):
    service, sender = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body")
    )
    cancelled = service.cancel(preview.operation_id, expected_revision=1)
    assert cancelled.state == OperationState.CANCELLED
    with pytest.raises(OutboxError):
        service.approve_local(preview.operation_id, preview.digest)
    assert sender.calls == 0


def test_approval_racing_update_never_approves_replacement_content(tmp_path):
    service, _sender = make_service(tmp_path)
    original = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Before")
    )

    def approve():
        try:
            service.approve_local(original.operation_id, original.digest)
            return "approved"
        except OutboxError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        approval = pool.submit(approve)
        update = pool.submit(
            service.update_draft,
            original.operation_id,
            expected_revision=1,
            changes={"body": "After"},
            request_key="race-update",
        )
        updated = update.result(timeout=2)
        approval_result = approval.result(timeout=2)

    assert updated.body == "After"
    assert service.status(original.operation_id).state == OperationState.SUPERSEDED
    assert service.status(updated.operation_id).state == OperationState.PREPARED
    assert approval_result in {"approved", "rejected"}


def test_send_racing_update_cannot_send_new_content_under_old_approval(tmp_path):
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
    original = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Before")
    )
    service.approve_local(original.operation_id, original.digest)

    with ThreadPoolExecutor(max_workers=2) as pool:
        sending = pool.submit(service.send, original.operation_id, 1)
        assert entered.wait(timeout=2)
        updating = pool.submit(
            service.update_draft,
            original.operation_id,
            expected_revision=1,
            changes={"body": "After"},
            request_key="send-update-race",
        )
        release.set()
        result = sending.result(timeout=2)
        with pytest.raises(OutboxError, match="stale"):
            updating.result(timeout=2)

    assert result.state == OperationState.SMTP_ACCEPTED
    assert sender.calls == 1


def test_send_racing_cancel_cannot_cancel_after_send_claim(tmp_path):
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
        EmailDraft(to=["recipient@example.test"], subject="Report", body="Body")
    )
    service.approve_local(preview.operation_id, preview.digest)

    with ThreadPoolExecutor(max_workers=2) as pool:
        sending = pool.submit(service.send, preview.operation_id, 1)
        assert entered.wait(timeout=2)
        cancelling = pool.submit(service.cancel, preview.operation_id, expected_revision=1)
        release.set()
        result = sending.result(timeout=2)
        with pytest.raises(OutboxError):
            cancelling.result(timeout=2)

    assert result.state == OperationState.SMTP_ACCEPTED
    assert sender.calls == 1


def test_history_is_bounded_metadata_without_message_body_or_attachment_bytes(tmp_path):
    service, _sender = make_service(tmp_path)
    preview = service.prepare(
        EmailDraft(to=["recipient@example.test"], subject="Secret subject", body="Secret body")
    )

    history = service.list_history(limit=1)

    assert len(history) == 1
    assert history[0]["operation_id"] == preview.operation_id
    assert history[0]["state"] == OperationState.PREPARED
    assert "Secret body" not in str(history)
    with pytest.raises(OutboxError, match="limit"):
        service.list_history(limit=101)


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
        "WHEN NEW.state = 'smtp_accepted' BEGIN SELECT RAISE(FAIL, 'synthetic sqlite failure'); END"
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


def test_unfinished_sending_blocks_new_send_until_recovery_and_local_reconciliation(
    tmp_path,
):
    service, sender = make_service(tmp_path)
    first = service.prepare(
        EmailDraft(to=["first@example.test"], subject="First", body="Accepted by SMTP")
    )
    service.approve_local(first.operation_id, first.digest)
    service._journal._db.execute(
        "CREATE TRIGGER reject_sent_state BEFORE UPDATE OF state ON send_operations "
        "WHEN NEW.state = 'smtp_accepted' BEGIN SELECT RAISE(FAIL, 'synthetic sqlite failure'); END"
    )

    with pytest.raises(OutboxError, match="journal completion failed"):
        service.send(first.operation_id)

    second = service.prepare(
        EmailDraft(to=["second@example.test"], subject="Second", body="Must stay blocked")
    )
    service.approve_local(second.operation_id, second.digest)
    with pytest.raises(OutboxError, match="unresolved SMTP"):
        service.send(second.operation_id)
    assert sender.calls == 1
    assert service._journal.get(first.operation_id).state is OperationState.SENDING

    service._journal.close()
    recovered = OutboxJournal(tmp_path / "outbox.sqlite3")
    assert recovered.get(first.operation_id).state is OperationState.UNKNOWN
    restarted = OutboxService(recovered, sender)
    third = restarted.prepare(
        EmailDraft(to=["third@example.test"], subject="Third", body="Still blocked")
    )
    restarted.approve_local(third.operation_id, third.digest)
    with pytest.raises(OutboxError, match="unresolved SMTP"):
        restarted.send(third.operation_id)
    assert sender.calls == 1
    assert restarted._journal.has_unresolved_smtp_outcome()
    restarted.reconcile_unknown(first.operation_id, outcome="not_found")
    assert restarted._journal.has_unresolved_smtp_outcome() is False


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
        repeated = second.result(timeout=2)

    assert result.state == OperationState.SENT
    assert repeated.state == OperationState.SENT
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


def test_expired_state_is_committed_when_update_expires_inside_journal_transaction(
    tmp_path, monkeypatch
):
    import easy_mail.storage as storage

    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    operation_id = journal.create(
        "f" * 64,
        datetime.now(UTC) + timedelta(seconds=1),
        "<prepared@example.test>",
    )
    monkeypatch.setattr(storage, "_utc_now", lambda: datetime.now(UTC) + timedelta(seconds=2))

    with pytest.raises(OutboxError, match="expired"):
        journal.create(
            "1" * 64,
            datetime.now(UTC) + timedelta(minutes=5),
            "<replacement@example.test>",
            request_type="update",
            request_key="expired-update",
            request_fingerprint="2" * 64,
            supersede_operation_id=operation_id,
            expected_revision=1,
        )

    assert journal.get(operation_id).state is OperationState.EXPIRED


def test_cancel_after_expiry_commits_expired_state_not_cancelled(tmp_path, monkeypatch):
    import easy_mail.storage as storage

    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    operation_id = journal.create(
        "3" * 64,
        datetime.now(UTC) + timedelta(seconds=1),
        "<prepared@example.test>",
    )
    monkeypatch.setattr(storage, "_utc_now", lambda: datetime.now(UTC) + timedelta(seconds=2))

    with pytest.raises(OutboxError, match="expired"):
        journal.cancel(operation_id, expected_revision=1)

    assert journal.get(operation_id).state is OperationState.EXPIRED


def test_terminal_state_cannot_regress(tmp_path):
    journal = OutboxJournal(tmp_path / "outbox.sqlite3")
    operation_id = journal.create(
        "c" * 64, datetime.now(UTC) + timedelta(minutes=5), "<prepared@example.test>"
    )
    journal.confirm(operation_id)
    journal.claim_send(operation_id)
    journal.complete(operation_id, "<prepared@example.test>")

    with pytest.raises(OutboxError, match="invalid operation state transition"):
        journal.fail(operation_id)
    assert journal.get(operation_id).state == OperationState.SENT
