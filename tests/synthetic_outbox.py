from __future__ import annotations

from easy_mail.outbox import OutboxService
from easy_mail.storage import OutboxError, SendAuthorization


class ConfirmedOnlyTestAuthorizer:
    def authorize(self, draft, sender, *, locally_confirmed):
        if not locally_confirmed:
            raise OutboxError("operation must be confirmed before send")
        return SendAuthorization("synthetic-test-policy", 1000, "local_review")


def synthetic_outbox_service(*args, **kwargs):
    return OutboxService(*args, authorizer=ConfirmedOnlyTestAuthorizer(), **kwargs)