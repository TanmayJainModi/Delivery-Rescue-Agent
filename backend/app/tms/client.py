"""The only code that talks to the TMS: waits its turn, retries, reads all pages."""
import logging
import math
import random
import time
from collections.abc import Callable, Iterator
from urllib.parse import quote

import httpx

from .errors import TmsAuthError, TmsRejected, TmsUnavailable
from .limiter import Priority, RateLimiter, account_id, limiter_for

log = logging.getLogger(__name__)
# httpx logs full URLs, which can contain a customer's pincode.
logging.getLogger("httpx").setLevel(logging.WARNING)

PER_PAGE = 50
MAX_FAILURES = 6
MAX_SLOW_DOWNS = 5
WRITE_PATHS = {
    "reattempt": "reattempt",
    "address": "address",
    "prepaid": "payment-mode",
    "rto": "rto",
    "opt_out": "opt-out",
}


class TmsClient:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        *,
        limiter: RateLimiter | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.account = account_id(api_key)
        self._limiter = limiter or limiter_for(api_key)
        self._sleep = sleep
        self._http = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx.Timeout(10.0),
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    # ---- reading ----

    def iter_ndr_pages(
        self, status: str = "open", priority: Priority = Priority.BACKGROUND
    ) -> Iterator[list[dict]]:
        """Pages of failed deliveries, last page (newest) first.

        When one is closed, the rest move to earlier pages. Reading backwards means
        we may see one twice but never miss one.
        """
        total = self._ndr_page(1, status, priority)["total"]
        for page in range(math.ceil(total / PER_PAGE), 0, -1):
            yield self._ndr_page(page, status, priority)["data"]

    def _ndr_page(self, page: int, status: str, priority: Priority) -> dict:
        return self._request(
            "GET", "/v1/ndr", "list ndrs", priority,
            params={"status": status, "page": page, "per_page": PER_PAGE},
        )

    def get_ndrs_for(self, awb: str, priority: Priority = Priority.LIVE) -> list[dict]:
        return self._request("GET", "/v1/ndr", "get ndr", priority, params={"awb": awb})["data"]

    def get_shipment(self, awb: str, priority: Priority = Priority.LIVE) -> dict:
        return self._request(
            "GET", f"/v1/shipments/{quote(awb, safe='')}", "get shipment", priority
        )

    def check_pincode(self, pincode: str, priority: Priority = Priority.LIVE) -> dict:
        return self._request(
            "GET", f"/v1/pincodes/{quote(pincode, safe='')}", "check pincode", priority
        )

    # ---- writing ----

    def send_write(
        self, awb: str, action: str, payload: dict, idempotency_key: str,
        priority: Priority = Priority.LIVE, on_retry: Callable[[], None] | None = None,
    ) -> dict:
        """Low-level write. Use TmsWriter instead: it saves the key first."""
        if not idempotency_key:
            raise ValueError("TMS writes must have an idempotency key")
        return self._request(
            "POST", f"/v1/shipments/{quote(awb, safe='')}/{WRITE_PATHS[action]}",
            f"write {action}", priority,
            json=payload, headers={"Idempotency-Key": idempotency_key}, on_retry=on_retry,
        )

    def create_test_ndr(self, reason_code: str, language: str | None,
                        customer_name: str) -> dict:
        """Sandbox only. A retry may create a spare one, which does no harm."""
        body = {"reason_code": reason_code, "customer_name": customer_name}
        if language:
            body["language"] = language
        return self._request("POST", "/v1/sandbox/ndr", "create test ndr", Priority.LIVE, json=body)

    # ---- shared by all requests ----

    def _request(self, method: str, path: str, label: str, priority: Priority,
                 on_retry: Callable[[], None] | None = None, **kwargs) -> dict:
        """Logs use `label`, never the path, body or key, as those can be private."""
        failures = slow_downs = 0
        while True:
            started = time.monotonic()
            self._limiter.acquire(priority)
            waited = time.monotonic() - started
            if waited > 3 and priority == Priority.LIVE:
                log.warning("Waited %.0fs for our turn, because of the TMS limit (%s)", waited, label)
            try:
                response = self._http.request(method, path, **kwargs)
            except httpx.TransportError as exc:
                problem = type(exc).__name__
            else:
                status = response.status_code
                if status == 429:
                    slow_downs += 1
                    if slow_downs > MAX_SLOW_DOWNS:
                        raise TmsUnavailable(f"{label}: still rate limited")
                    wait = _retry_after(response)
                    log.warning("TMS asked us to slow down for %.0fs (%s)", wait, label)
                    self._limiter.pause(wait)
                    continue
                if status in (401, 403):
                    raise TmsAuthError(f"{label}: API key refused ({status})")
                if response.is_success:
                    try:
                        body = response.json()
                    except ValueError:
                        body = None
                    if isinstance(body, dict):
                        return body
                    problem = "unreadable reply"
                elif status >= 500 or status == 408:
                    problem = f"HTTP {status}"
                else:
                    raise _rejection(response)

            failures += 1
            if failures >= MAX_FAILURES:
                log.error("TMS %s failed %d times, last: %s", label, failures, problem)
                raise TmsUnavailable(f"{label}: {problem} after {failures} tries")
            log.warning("TMS %s failed (%s), retrying", label, problem)
            if on_retry:
                on_retry()
            # 0.5s, 1s, 2s, 4s, 8s, with some randomness so retries spread out
            self._sleep(min(8.0, 0.5 * 2 ** (failures - 1)) * random.uniform(0.7, 1.3))


def _retry_after(response: httpx.Response) -> float:
    try:
        return min(60.0, max(1.0, float(response.headers["Retry-After"])))
    except (KeyError, ValueError):
        return 5.0


def _rejection(response: httpx.Response) -> TmsRejected:
    try:
        error = response.json()["error"]
        return TmsRejected(response.status_code, error["code"], error["message"])
    except (ValueError, KeyError, TypeError):
        return TmsRejected(response.status_code, "UNKNOWN", "Unexpected reply from the TMS")
