from app.core.config import settings
from app.services import shiprocket


def test_shiprocket_adapter_authenticates_and_creates_order(monkeypatch):
    monkeypatch.setattr(settings, "shiprocket_email", "merchant@example.com")
    monkeypatch.setattr(settings, "shiprocket_password", "test-password")
    monkeypatch.setattr(settings, "shiprocket_base_url", "https://api.shiprocket.test/v1/external")
    calls = []

    class Response:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if url.endswith("/auth/login"):
            return Response({"token": "short-lived-token"})
        return Response({"shipment_id": 12345})

    def fake_request(method, url, **kwargs):
        calls.append((url, kwargs))
        return Response({"shipment_id": 12345})

    monkeypatch.setattr(shiprocket.httpx, "post", fake_post)
    monkeypatch.setattr(shiprocket.httpx, "request", fake_request)
    result = shiprocket.create_shipment(
        {
            "number": "MWO-TEST-1",
            "order_date": "2027-01-02T12:00:00+00:00",
            "customer_name": "Test Buyer",
            "address": "12 Market Road",
            "city": "Hyderabad",
            "state": "Telangana",
            "pincode": "500001",
            "email": "buyer@example.com",
            "phone": "9999999999",
            "payment_status": "paid",
            "payment_method": "online",
            "subtotal_rupees": 500.0,
            "total_rupees": 500.0,
        },
        [{"name": "Test product", "sku": "SKU-1", "units": 1, "selling_price": 500.0}],
    )
    assert result["shipment_id"] == 12345
    assert calls[0][0].endswith("/auth/login")
    assert calls[1][1]["headers"]["Authorization"] == "Bearer short-lived-token"
    assert calls[1][1]["json"]["payment_method"] == "Prepaid"


def test_shiprocket_requires_credentials(monkeypatch):
    monkeypatch.setattr(settings, "shiprocket_email", "")
    monkeypatch.setattr(settings, "shiprocket_password", "")
    from app.core.errors import ServiceUnavailable

    try:
        shiprocket.track_awb("AWB-1")
        assert False, "expected provider configuration failure"
    except ServiceUnavailable:
        pass


def test_delhivery_booking_and_tracking_adapter(monkeypatch):
    from app.services import delhivery

    monkeypatch.setattr(settings, "delhivery_api_token", "delhivery-test-token")
    calls = []

    class Response:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return Response({"packages": [{"waybill": "DLV123456"}]})

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return Response({"ShipmentData": [{"Shipment": {"Status": {"Status": "In Transit"}}}]})

    monkeypatch.setattr(delhivery.httpx, "post", fake_post)
    monkeypatch.setattr(delhivery.httpx, "get", fake_get)
    booked = delhivery.create_shipment(
        {
            "number": "MWO-DEL-1", "customer_name": "Buyer",
            "address": "12 Market Road", "city": "Hyderabad",
            "state": "Telangana", "pincode": "500001", "phone": "9999999999",
            "payment_method": "cod", "total_rupees": 500,
        },
        [{"name": "Test item", "units": 1}],
        "Primary",
    )
    assert booked["waybill"] == "DLV123456"
    assert calls[0][1]["headers"]["Authorization"] == "Token delhivery-test-token"
    tracked = delhivery.track_shipment("DLV123456")
    assert tracked["status"] == "In Transit"



def test_delhivery_reverse_pickup_and_label(monkeypatch):
    from app.services import delhivery

    monkeypatch.setattr(settings, "delhivery_api_token", "delhivery-test-token")
    calls = []

    class Response:
        headers = {"content-type": "application/json"}
        content = b""

        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return Response({"packages": [{"waybill": "DLVRETURN123"}]})

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return Response({"url": "https://labels.delhivery.test/DLVRETURN123.pdf"})

    monkeypatch.setattr(delhivery.httpx, "post", fake_post)
    monkeypatch.setattr(delhivery.httpx, "get", fake_get)
    returned = delhivery.create_return_shipment(
        {
            "number": "MWO-DEL-2", "customer_name": "Buyer",
            "address": "12 Market Road", "city": "Hyderabad",
            "state": "Telangana", "pincode": "500001", "phone": "9999999999",
            "total_rupees": 500,
        },
        [{"name": "Test item", "units": 1}],
        "Primary",
        {
            "name": "Seller Shop", "address": "Seller Road", "city": "Hyderabad",
            "state": "Telangana", "pincode": "500002", "phone": "8888888888",
        },
        "Damaged item",
    )
    assert returned["waybill"] == "DLVRETURN123"
    payload = calls[0][1]["data"]["data"]
    assert '"payment_mode": "Pickup"' in payload
    assert '"return_pin": "500002"' in payload

    label = delhivery.get_shipping_label("DLVRETURN123")
    assert label["label_url"] == "https://labels.delhivery.test/DLVRETURN123.pdf"
    assert calls[1][1]["params"] == {"wbns": "DLVRETURN123", "pdf": "True"}
