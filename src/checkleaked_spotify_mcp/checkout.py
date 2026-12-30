"""A free trial or a purchase from the conversation: the client of the key checkout's agent API.

The user only gives an email and reads a code (trial) or pays on a web page (purchase). The
checkout answers with an id and a secret token, which the tools hand to the model as one
``purchase`` value. Prices, orders and keys belong to the checkout:
https://spotify-sub.checkleaked.com/api/agent

Nothing here logs a request: it can carry a token or a key.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, Optional, Tuple

import requests
from mcp.server.mcpserver.exceptions import ToolError

from .config import CHECKOUT_URL

_HANDLE_RE = re.compile(r"^([A-Za-z0-9_-]{4,80})~([A-Za-z0-9_-]{32})$")
#: Seconds between two looks at an order.
POLL_SECONDS = 8.0
#: The longest ``purchase_status`` waits for a payment.
MAX_WAIT_SECONDS = 45
#: Its answer comes within this, the last look included: most MCP clients give a tool 60 s.
_STATUS_CALL_SECONDS = 55.0
_TIMEOUT_SECONDS = 30.0

NOT_OPENED = (
    f"The checkout could not be reached and nothing was charged. Try again in a minute, or let the user buy at {CHECKOUT_URL}."
)
#: The answer that got lost may have been a yes: a second trial for that address would open nothing.
TRIAL_NOT_KNOWN = (
    "The checkout did not answer, so it is not known whether the mail was sent. Ask the user to look for it: the key in it "
    "works on its own, as SPOTIFY_API_KEY. If no mail came after a few minutes, start the trial again."
)
NOT_KNOWN = (
    "The checkout could not be reached, so it is not known where this stands. Ask again in a minute with the same "
    "`purchase`, and do not open another one."
)


def is_trial(purchase: str) -> bool:
    return purchase.strip().startswith("trial_")


class Checkout:
    """``session`` is a ``requests.Session`` (tests pass a fake one)."""

    def __init__(self, user_agent: str, session: Any = None, poll_seconds: float = POLL_SECONDS) -> None:
        self._session = session if session is not None else requests.Session()
        self._user_agent = user_agent
        self._poll_seconds = poll_seconds

    def guide(self) -> Dict[str, Any]:
        return self._call("GET", "/api/agent", None, NOT_KNOWN)

    def open(self, order: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
        """Open an order: its ``purchase`` value, and what the checkout said of it."""

        answer = self._call("POST", "/api/agent/orders", {**order, "client": self._client()}, NOT_OPENED)
        return f"{answer['orderId']}~{answer['token']}", answer

    def open_trial(self, email: str) -> str:
        answer = self._call("POST", "/api/agent/trials", {"email": email, "client": self._client()}, TRIAL_NOT_KNOWN)
        return f"{answer['trialId']}~{answer['token']}"

    def confirm_trial(self, purchase: str, code: str) -> Dict[str, Any]:
        if not is_trial(purchase):
            raise ToolError("That is not a free trial. Pass `purchase` exactly as start_trial returned it.")
        return self._call("POST", "/api/agent/trials/confirm", {**self._holder(purchase), "code": code}, NOT_KNOWN)

    def status(self, purchase: str, wait_seconds: float = 0) -> Dict[str, Any]:
        """Where an order or a trial stands, waiting a little for the payment to arrive."""

        path = "/api/agent/trials/key" if is_trial(purchase) else "/api/agent/orders/status"
        holder = self._holder(purchase)
        started = time.monotonic()
        deadline = started + wait_seconds

        def look() -> Dict[str, Any]:
            left = started + _STATUS_CALL_SECONDS - time.monotonic()
            return self._call("POST", path, holder, NOT_KNOWN, timeout=max(1.0, min(_TIMEOUT_SECONDS, left)))

        answer = look()
        while answer.get("status") == "awaiting_payment" and time.monotonic() + self._poll_seconds <= deadline:
            time.sleep(self._poll_seconds)
            try:
                answer = look()
            except ToolError:
                break  # The last answer still stands; the model asks again.
        return answer

    def _client(self) -> str:
        return self._user_agent.split(" ", 1)[0]

    @staticmethod
    def _holder(purchase: str) -> Dict[str, str]:
        parts = _HANDLE_RE.match(purchase.strip())
        if not parts:
            raise ToolError("That is not a purchase id. Pass `purchase` exactly as buy_requests or start_trial returned it.")
        return {"trialId" if is_trial(purchase) else "orderId": parts.group(1), "token": parts.group(2)}

    def _call(
        self,
        method: str,
        path: str,
        body: Optional[Dict[str, Any]],
        unreachable: str,
        timeout: float = _TIMEOUT_SECONDS,
    ) -> Dict[str, Any]:
        headers = {"accept": "application/json", "user-agent": self._user_agent}
        if body is not None:
            headers["content-type"] = "application/json"
        try:
            response = self._session.request(
                method,
                f"{CHECKOUT_URL}{path}",
                headers=headers,
                data=None if body is None else json.dumps(body),
                timeout=timeout,
            )
            answer = json.loads(response.content)
        except (requests.RequestException, ValueError):
            raise ToolError(unreachable) from None
        data = answer.get("data") if isinstance(answer, dict) else None
        if isinstance(data, dict) and answer.get("success") is True:
            return data
        error = answer.get("error") if isinstance(answer, dict) else None
        raise ToolError(error if isinstance(error, str) and error else f"The checkout answered HTTP {response.status_code}.")
