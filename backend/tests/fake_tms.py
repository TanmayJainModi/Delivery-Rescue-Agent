"""A pretend TMS that copies how the real sandbox behaved when we tested it."""
import json
import threading

import httpx


class FakeTms:
    def __init__(self, ndr_count: int = 0):
        self.ndrs: list[dict] = []
        self.add_ndrs(ndr_count)
        self.refuse: dict[str, str] = {}  # action -> error code
        self.before_request = lambda number: None
        self.shipments: dict[str, dict] = {}
        self.replies: dict[str, dict] = {}
        self.keys: list[str] = []
        self.requests = 0
        # Upcoming faults, one per request: "500", "429", "lost_timeout",
        # "lost_500", "garbled" (the last three save the write first), or "ok"
        self.faults: list[str] = []
        self._lock = threading.Lock()

    def add_ndrs(self, count: int) -> None:
        for i in range(len(self.ndrs), len(self.ndrs) + count):
            self.ndrs.append({
                "ndr_id": f"N{i}", "awb": f"A{i}", "brand": "Plum",
                "reason_code": "ADDRESS_ISSUE", "courier_remark": "Pincode mismatch",
                "attempt_no": 1, "attempted_at": f"2026-12-26T{i // 60:02}:{i % 60:02}:00.000Z",
                "payment_mode": "COD", "cod_amount": 399,
                # N0 and N1 are the same customer
                "customer": {"name": "Test", "phone": f"90000{max(i, 1):05}",
                             "preferred_language": None},
                "address": {"line1": "1, Test Road", "city": "Pune", "pincode": "411021"},
                "items": [],
            })

    def shipment(self, awb: str) -> dict:
        return self.shipments.setdefault(awb, {
            "awb": awb, "status": "NDR", "payment_mode": "COD", "next_attempt": None,
            "address": {}, "opted_out": False, "timeline": [],
        })

    def __call__(self, request: httpx.Request) -> httpx.Response:
        with self._lock:
            self.requests += 1
            self.before_request(self.requests)
            fault = self.faults.pop(0) if self.faults else "ok"
            if fault == "500":
                return httpx.Response(500, json={"error": {"code": "X", "message": "x"}})
            if fault == "429":
                return httpx.Response(429, headers={"Retry-After": "1"})
            response = self._handle(request)
            if fault == "lost_timeout":
                raise httpx.ReadTimeout("lost", request=request)
            if fault == "lost_500":
                return httpx.Response(500, text="oops")
            if fault == "garbled":
                return httpx.Response(200, text='{"awb": "A')
            return response

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/ndr":
            if awb := request.url.params.get("awb"):
                return httpx.Response(200, json={"data": [n for n in self.ndrs if n["awb"] == awb]})
            page = int(request.url.params["page"])
            size = int(request.url.params["per_page"])
            data = self.ndrs[(page - 1) * size: page * size]
            more = page * size < len(self.ndrs)
            return httpx.Response(200, json={
                "data": data, "total": len(self.ndrs), "next_page": page + 1 if more else None})
        if path == "/v1/sandbox/ndr":  # like the real one: a copy of the first parcel
            body = json.loads(request.content)
            number = len(self.ndrs)
            self.add_ndrs(1)
            self.ndrs[number].update(
                reason_code=body["reason_code"],
                courier_remark="Phone switched off, no answer at door",
                customer={"name": body["customer_name"], "phone": "9000000001",
                          "preferred_language": body.get("language")})
            return httpx.Response(200, json=self.ndrs[number])
        parts = path.split("/")
        if parts[2] == "pincodes":
            return httpx.Response(200, json={"pincode": parts[3], "valid": len(parts[3]) == 6,
                                             "serviceable": not parts[3].startswith("9")})
        shipment = self.shipment(parts[3])
        if request.method == "GET":
            return httpx.Response(200, json=shipment)

        key = request.headers.get("Idempotency-Key")
        self.keys.append(key)
        if key in self.replies:  # like the real one: ignores any new details
            return httpx.Response(200, json=self.replies[key])
        body = json.loads(request.content)
        action = parts[4]
        if code := self.refuse.get(action):
            return httpx.Response(422, json={"error": {"code": code, "message": "no"}})
        if action == "reattempt":
            if body["date"] == "2026-12-27":
                return httpx.Response(
                    422, json={"error": {"code": "SUNDAY", "message": "No deliveries on Sunday"}})
            shipment["next_attempt"] = {"date": body["date"], "slot": body["slot"]}
            shipment["status"] = "REATTEMPT_SCHEDULED"
        elif action == "address":
            shipment["address"] = body
        elif action == "payment-mode":
            shipment["payment_mode"] = "PREPAID_PENDING"
            shipment["payment_link"] = "https://pay.test/1"
        elif action == "rto":
            shipment["status"] = "RTO_CONFIRMED"
        elif action == "opt-out":
            shipment["opted_out"] = True
        shipment["timeline"].append(action)
        self.replies[key] = json.loads(json.dumps(shipment))
        return httpx.Response(200, json=shipment)
