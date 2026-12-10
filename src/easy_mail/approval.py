from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import socket
import socketserver
import threading
from typing import Any, cast

from easy_mail.auth import SecretStore
from easy_mail.models import AttachmentMetadata, OperationPreview
from easy_mail.outbox import OutboxService


class _ApprovalHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        server = cast(_ApprovalTCPServer, self.server)
        try:
            request = json.loads(self.rfile.readline(2_000_000))
            if not isinstance(request, dict) or not hmac.compare_digest(
                str(request.get("token", "")), server.token
            ):
                self._reply({"error": "local approval channel rejected"})
                return
            operation_id = str(request.get("operation_id", ""))
            if request.get("action") == "preview":
                response = server.outbox.approval_preview(operation_id).model_dump()
            elif request.get("action") == "attachment":
                metadata, content = server.outbox.attachment_content(
                    operation_id, int(request.get("index", -1))
                )
                response = {
                    "metadata": metadata.model_dump(),
                    "data_base64": base64.b64encode(content).decode("ascii"),
                }
            elif request.get("action") == "approve":
                result = server.outbox.approve_local(operation_id, str(request.get("digest", "")))
                response = result.model_dump()
            elif request.get("action") == "unknown_status":
                result = server.outbox.status(operation_id)
                if result.state != "unknown":
                    raise RuntimeError("operation does not have an unknown SMTP result")
                response = result.model_dump()
            elif request.get("action") == "reconcile_unknown":
                result = server.outbox.reconcile_unknown(
                    operation_id, outcome=str(request.get("outcome", ""))
                )
                response = result.model_dump()
            else:
                response = {"error": "unsupported local approval action"}
            self._reply(response)
        except Exception as exc:
            self._reply({"error": str(exc) if isinstance(exc, RuntimeError) else "approval failed"})

    def _reply(self, value: dict[str, Any]) -> None:
        self.wfile.write(json.dumps(value).encode("utf-8") + b"\n")


class _ApprovalTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, address: tuple[str, int], token: str, outbox: OutboxService) -> None:
        self.token = token
        self.outbox = outbox
        super().__init__(address, _ApprovalHandler)


class ApprovalChannelServer:
    """Loopback-only approval API used by the local CLI, never exposed as an MCP tool."""

    def __init__(self, outbox: OutboxService, store: SecretStore) -> None:
        self.outbox = outbox
        self.store = store
        self._server: _ApprovalTCPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> ApprovalChannelServer:
        token = secrets.token_urlsafe(32)
        self._server = _ApprovalTCPServer(("127.0.0.1", 0), token, self.outbox)
        try:
            self.store.set("approval_channel_token", token)
            self.store.set("approval_channel_port", str(self._server.server_address[1]))
        except Exception:
            self._server.server_close()
            self._server = None
            raise RuntimeError("local approval channel could not be initialized") from None
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def close(self) -> None:
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self.store.delete("approval_channel_token")
        self.store.delete("approval_channel_port")
        self._server = None


class ApprovalChannelClient:
    def __init__(self, store: SecretStore) -> None:
        self.store = store

    def get_preview(self, operation_id: str) -> OperationPreview:
        response = self._request({"action": "preview", "operation_id": operation_id})
        return OperationPreview.model_validate(response)

    def approve(self, operation_id: str, digest: str) -> dict[str, Any]:
        return self._request({"action": "approve", "operation_id": operation_id, "digest": digest})

    def get_attachment(self, operation_id: str, index: int) -> tuple[AttachmentMetadata, bytes]:
        response = self._request(
            {"action": "attachment", "operation_id": operation_id, "index": index},
            max_response_bytes=16 * 1024 * 1024,
        )
        try:
            metadata = AttachmentMetadata.model_validate(response["metadata"])
            content = base64.b64decode(response["data_base64"], validate=True)
        except (KeyError, ValueError, TypeError) as exc:
            raise RuntimeError("local approval channel returned invalid attachment data") from exc
        if len(content) != metadata.size_bytes:
            raise RuntimeError("local approval channel attachment size verification failed")
        if not hmac.compare_digest(hashlib.sha256(content).hexdigest(), metadata.sha256):
            raise RuntimeError("local approval channel attachment hash verification failed")
        return metadata, content

    def get_unknown_status(self, operation_id: str) -> dict[str, Any]:
        return self._request({"action": "unknown_status", "operation_id": operation_id})

    def reconcile_unknown(self, operation_id: str, outcome: str) -> dict[str, Any]:
        return self._request(
            {"action": "reconcile_unknown", "operation_id": operation_id, "outcome": outcome}
        )

    def _request(
        self, payload: dict[str, Any], *, max_response_bytes: int = 2_000_000
    ) -> dict[str, Any]:
        token = self.store.get("approval_channel_token")
        port = self.store.get("approval_channel_port")
        if not token or not port:
            raise RuntimeError("local approval channel is unavailable")
        payload["token"] = token
        try:
            with socket.create_connection(("127.0.0.1", int(port)), timeout=5) as connection:
                connection.sendall(json.dumps(payload).encode("utf-8") + b"\n")
                with connection.makefile("rb") as response_stream:
                    response = json.loads(response_stream.readline(max_response_bytes))
        except (OSError, ValueError, json.JSONDecodeError):
            raise RuntimeError("local approval channel is unavailable") from None
        if not isinstance(response, dict):
            raise RuntimeError("local approval channel returned an invalid response")
        if "error" in response:
            raise RuntimeError(str(response["error"]))
        return response
