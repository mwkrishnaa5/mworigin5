import hashlib
import hmac
import math
import httpx
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.config import settings
from app.core.deps import CurrentUser, OptionalUser
from app.core.errors import Forbidden, NotFound, ValidationError
from app.core.utils import paginate
from app.models import ChannelConversation, ChannelMessage, CrmCustomer, Order, OrderComplaint, OrderEvent, Product, ProductImage, ProviderWebhookEvent, Quotation, SellerWebsite, SiteCart, WhatsAppConnection
from app.schemas.models import (
    HandoffItemOut,
    OrderComplaintOut,
    OrderPaymentReferenceIn,
    OrderOut,
    Page,
    PublicCheckoutOut,
    PublicOrderCreateIn,
    PublicOrderOut,
)
from app.services import advertising
from app.services.commerce import checkout_from_handoff, invoice_html, place_order, public_order_out
from app.services.provider_security import (
    ProviderSignatureError,
    verify_meta_appsecret_proof,
    verify_razorpay_webhook,
    verify_shared_secret_token,
)
from app.services.order_evidence import (
    read_complaint_evidence,
    read_complaint_upload,
    save_complaint_evidence,
)
from app.core.rate_limit import client_key, limiter

router = APIRouter(tags=["public commerce"])


def _require_customer(user) -> None:
    if user and (user.role != "customer" or user.account_type != "customer"):
        raise Forbidden("Only customer accounts can place or view website orders")


def _published_website(db: Session, slug: str) -> SellerWebsite:
    website = (
        db.query(SellerWebsite)
        .filter(SellerWebsite.slug == slug, SellerWebsite.status == "published")
        .first()
    )
    if not website:
        raise NotFound("Website not found")
    return website


def _cart_identity(website: SellerWebsite, cart_key: str, user) -> tuple[str, str | None]:
    if user:
        return hashlib.sha256(f"user:{user.id}".encode()).hexdigest(), user.id
    token = (cart_key or "").strip()
    if len(token) < 20 or len(token) > 100:
        raise ValidationError("A valid cart key is required")
    return hashlib.sha256(f"guest:{token}".encode()).hexdigest(), None


def _merge_cart_items(*item_sets: list[dict]) -> list[dict]:
    quantities: dict[str, int] = {}
    for rows in item_sets:
        for row in rows or []:
            product_id = str(row.get("product_id", ""))
            quantity = row.get("quantity", 0)
            if product_id and isinstance(quantity, int) and not isinstance(quantity, bool) and quantity > 0:
                quantities[product_id] = min(100_000, quantities.get(product_id, 0) + quantity)
    return [{"product_id": product_id, "quantity": quantity} for product_id, quantity in quantities.items()]


@router.get("/public/sites/{slug}/cart")
def get_site_cart(
    slug: str,
    user: OptionalUser,
    cart_key: str = Query(default="", min_length=20, max_length=100),
    db: Session = Depends(get_db),
):
    website = _published_website(db, slug)
    _require_customer(user)
    identity_hash, user_id = _cart_identity(website, cart_key, user)
    now = datetime.now(timezone.utc)
    row = (
        db.query(SiteCart)
        .filter(
            SiteCart.website_id == website.id,
            SiteCart.cart_key_hash == identity_hash,
            SiteCart.expires_at > now,
        )
        .first()
    )
    if not row and user and cart_key:
        guest_hash = hashlib.sha256(f"guest:{cart_key.strip()}".encode()).hexdigest()
        row = (
            db.query(SiteCart)
            .filter(
                SiteCart.website_id == website.id,
                SiteCart.cart_key_hash == guest_hash,
                SiteCart.expires_at > now,
            )
            .first()
        )
        if row:
            row.cart_key_hash = identity_hash
            row.customer_user_id = user_id
            row.expires_at = now + timedelta(days=30)
            db.commit()
    return {"items": row.items if row else [], "updated_at": row.updated_at if row else None}


@router.put("/public/sites/{slug}/cart")
def save_site_cart(
    slug: str,
    payload: dict,
    user: OptionalUser = None,
    db: Session = Depends(get_db),
):
    website = _published_website(db, slug)
    _require_customer(user)
    if not website.accept_orders or website.mode != "minuteway":
        raise ValidationError("This website is not accepting storefront carts")
    identity_hash, user_id = _cart_identity(website, str(payload.get("cart_key", "")), user)
    raw_items = payload.get("items")
    if not isinstance(raw_items, list) or len(raw_items) > 100:
        raise ValidationError("Cart items must be a list of at most 100 products")
    normalized = []
    for item in raw_items:
        if not isinstance(item, dict):
            raise ValidationError("Invalid cart item")
        product_id = str(item.get("product_id", "")).strip()
        quantity = item.get("quantity")
        if not product_id or not isinstance(quantity, int) or isinstance(quantity, bool) or not 1 <= quantity <= 100_000:
            raise ValidationError("Each cart item needs a product ID and a valid quantity")
        normalized.append({"product_id": product_id, "quantity": quantity})
    product_ids = {item["product_id"] for item in normalized}
    if product_ids:
        found = {
            row.id for row in db.query(Product).filter(
                Product.id.in_(product_ids),
                Product.seller_id == website.seller_id,
                Product.status == "active",
            ).all()
        }
        if found != product_ids:
            raise ValidationError("Cart contains a product that is unavailable in this storefront")
    now = datetime.now(timezone.utc)
    row = (
        db.query(SiteCart)
        .filter(SiteCart.website_id == website.id, SiteCart.cart_key_hash == identity_hash)
        .first()
    )
    if not row:
        row = SiteCart(
            website_id=website.id,
            seller_id=website.seller_id,
            customer_user_id=user_id,
            cart_key_hash=identity_hash,
            items=normalized,
            expires_at=now + timedelta(days=30),
        )
        db.add(row)
    else:
        row.items = normalized
        row.customer_user_id = user_id
        row.expires_at = now + timedelta(days=30)
    db.commit()
    db.refresh(row)
    return {"items": row.items, "updated_at": row.updated_at}


@router.delete("/public/sites/{slug}/cart")
def clear_site_cart(
    slug: str,
    cart_key: str = Query(default="", min_length=20, max_length=100),
    user: OptionalUser = None,
    db: Session = Depends(get_db),
):
    website = _published_website(db, slug)
    _require_customer(user)
    identity_hash, _user_id = _cart_identity(website, cart_key, user)
    db.query(SiteCart).filter(
        SiteCart.website_id == website.id,
        SiteCart.cart_key_hash == identity_hash,
    ).delete(synchronize_session=False)
    db.commit()
    return {"items": []}


@router.get("/public/sites/{slug}/checkout", response_model=PublicCheckoutOut)
def checkout(
    slug: str,
    db: Session = Depends(get_db),
    handoff: str | None = Query(default=None, max_length=48),
    product_id: str | None = Query(default=None, max_length=36),
    quantity: int = Query(default=1, ge=1, le=100_000),
):
    website = _published_website(db, slug)
    items = []
    if handoff and product_id:
        raise ValidationError("Use either an enquiry handoff or a product checkout link")
    quotation = None
    if handoff:
        _handoff, _enquiry, raw_items = checkout_from_handoff(db, website, handoff)
        items = [HandoffItemOut(**row) for row in raw_items]
        quotation = db.get(Quotation, _handoff.quotation_id) if _handoff.quotation_id else None
    elif product_id:
        if website.mode != "minuteway" or not website.accept_orders:
            raise ValidationError("This website is not accepting product checkout orders")
        product = (
            db.query(Product)
            .filter(
                Product.id == product_id,
                Product.seller_id == website.seller_id,
                Product.status == "active",
            )
            .first()
        )
        if not product:
            raise NotFound("Product not found")
        if quantity < product.moq:
            raise ValidationError(
                f"Order quantity must be at least {product.moq} {product.unit}(s)",
                {"minimum": product.moq},
            )
        image = (
            db.query(ProductImage)
            .filter(ProductImage.product_id == product.id)
            .order_by(ProductImage.sort_order)
            .first()
        )
        items = [
            HandoffItemOut(
                product_id=product.id,
                name=product.name,
                sku=product.sku,
                quantity=quantity,
                unit_price_paise=product.price_paise,
                image_path=image.path if image else "",
                moq=product.moq,
            )
        ]
    return PublicCheckoutOut(
        website=website,
        seller=website.seller if hasattr(website, "seller") else _seller(db, website.seller_id),
        items=items,
        handoff_token=handoff,
        accept_orders=website.accept_orders,
        quotation_id=quotation.id if quotation else None,
        quotation_subtotal_paise=quotation.subtotal_paise if quotation else None,
        quotation_tax_paise=quotation.tax_paise if quotation else 0,
        quotation_shipping_paise=quotation.shipping_paise if quotation else 0,
        quotation_total_paise=quotation.total_paise if quotation else None,
    )


def _seller(db: Session, seller_id: str):
    from app.models import Seller

    seller = db.get(Seller, seller_id)
    if not seller:
        raise NotFound("Seller not found")
    return seller


def _order_by_public_token(db: Session, token: str) -> Order:
    order = db.query(Order).filter(Order.public_token == token).first()
    if not order:
        raise NotFound("Order not found")
    return order


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"


def _complaint_out(complaint: OrderComplaint, order: Order) -> OrderComplaintOut:
    return OrderComplaintOut(
        id=complaint.id,
        order_id=complaint.order_id,
        category=complaint.category,
        description=complaint.description,
        status=complaint.status,
        resolution_note=complaint.resolution_note,
        evidence_urls=[
            f"/api/v1/public/orders/{order.public_token}/complaints/{complaint.id}/evidence/{index}"
            for index, _key in enumerate(complaint.evidence_keys or [])
        ],
        created_at=complaint.created_at,
        updated_at=complaint.updated_at,
    )


@router.post("/public/sites/{slug}/orders", response_model=PublicOrderOut, status_code=201)
def create_order(
    slug: str,
    payload: PublicOrderCreateIn,
    user: OptionalUser,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    limiter.check(client_key(request, "public_checkout"), 20, 3600)
    _require_customer(user)
    website = _published_website(db, slug)
    order = place_order(db, website, payload, user.id if user else None)
    advertising.record_ad_conversion(
        db,
        click_event_id=payload.ad_click_id,
        conversion_type="order",
        seller_id=website.seller_id,
        product_ids={item.product_id for item in payload.items},
        order_id=order.id,
        value_paise=order.total_paise,
        evidence_status="platform_order_created",
    )
    db.commit()
    _no_store(response)
    return public_order_out(db, order)


@router.get("/public/orders/{token}", response_model=PublicOrderOut)
def track_order(token: str, response: Response, db: Session = Depends(get_db)):
    order = _order_by_public_token(db, token)
    _no_store(response)
    return public_order_out(db, order)


@router.get("/webhooks/whatsapp")
def verify_whatsapp_webhook(
    mode: str = Query(default="", alias="hub.mode"),
    verify_token: str = Query(default="", alias="hub.verify_token"),
    challenge: str = Query(default="", alias="hub.challenge"),
):
    if (
        mode != "subscribe"
        or not settings.whatsapp_verify_token
        or not verify_shared_secret_token(verify_token, settings.whatsapp_verify_token)
    ):
        raise Forbidden("WhatsApp webhook verification failed")
    return Response(content=challenge, media_type="text/plain")


@router.post("/webhooks/whatsapp")
async def receive_whatsapp_webhook(request: Request, db: Session = Depends(get_db)):
    raw_body = await request.body()
    signature = request.headers.get("x-hub-signature-256", "")
    if not verify_meta_appsecret_proof(raw_body, signature, settings.meta_app_secret):
        raise Forbidden("Invalid WhatsApp webhook signature")
    try:
        payload = await request.json()
    except ValueError as exc:
        raise ValidationError("Invalid WhatsApp webhook JSON") from exc
    stored = 0
    for entry in payload.get("entry", []) if isinstance(payload, dict) else []:
        for change in entry.get("changes", []) if isinstance(entry, dict) else []:
            value = change.get("value", {}) if isinstance(change, dict) else {}
            for status_row in value.get("statuses", []) if isinstance(value, dict) else []:
                message_id = str(status_row.get("id", ""))[:120]
                status_name = str(status_row.get("status", ""))[:30]
                timestamp = str(status_row.get("timestamp", ""))[:40]
                if not message_id or status_name not in {"sent", "delivered", "read", "failed"}:
                    continue
                parent = db.query(ProviderWebhookEvent).filter(
                    ProviderWebhookEvent.provider == "whatsapp",
                    ProviderWebhookEvent.provider_event_id == message_id,
                ).first()
                event_key = f"{message_id}:{status_name}:{timestamp}"[:160]
                if db.query(ProviderWebhookEvent.id).filter(
                    ProviderWebhookEvent.provider == "whatsapp",
                    ProviderWebhookEvent.provider_event_id == event_key,
                ).first():
                    continue
                db.query(ChannelMessage).filter(
                    ChannelMessage.provider_message_id == message_id,
                ).update({ChannelMessage.status: status_name}, synchronize_session=False)
                event = ProviderWebhookEvent(
                    provider="whatsapp",
                    provider_event_id=event_key,
                    event_type=f"message.{status_name}",
                    payload={
                        "message_id": message_id,
                        "status": status_name,
                        "timestamp": timestamp,
                        "error_count": len(status_row.get("errors", [])),
                    },
                    status="processed",
                    order_id=parent.order_id if parent else None,
                    processed_at=datetime.now(timezone.utc),
                )
                db.add(event)
                if parent and parent.order_id:
                    db.add(
                        OrderEvent(
                            order_id=parent.order_id,
                            event_type=f"whatsapp.message_{status_name}",
                            actor_role="system",
                            note=f"WhatsApp message {status_name} callback received.",
                            meta={"message_id": message_id},
                        )
                    )
                stored += 1
            metadata = value.get("metadata", {}) if isinstance(value, dict) else {}
            phone_number_id = str(metadata.get("phone_number_id", ""))[:80] if isinstance(metadata, dict) else ""
            connection = db.query(WhatsAppConnection).filter(
                WhatsAppConnection.provider_phone_number_id == phone_number_id,
                WhatsAppConnection.mode == "cloud_api",
                WhatsAppConnection.status.in_(("configured", "verified")),
            ).first() if phone_number_id else None
            contacts = value.get("contacts", []) if isinstance(value, dict) else []
            contact_map = {
                str(row.get("wa_id", "")): str((row.get("profile") or {}).get("name", ""))
                for row in contacts if isinstance(row, dict)
            }
            for message in value.get("messages", []) if isinstance(value, dict) else []:
                message_id = str(message.get("id", ""))[:200]
                wa_id = str(message.get("from", ""))[:20]
                if not message_id or not wa_id or not connection:
                    continue
                if db.query(ChannelMessage.id).filter(ChannelMessage.provider_message_id == message_id).first():
                    continue
                body = ""
                message_type = str(message.get("type", ""))
                if message_type == "text":
                    body = str((message.get("text") or {}).get("body", ""))[:4096]
                elif message_type == "button":
                    body = str((message.get("button") or {}).get("text", ""))[:4096]
                elif message_type == "interactive":
                    interactive = message.get("interactive") or {}
                    selected = interactive.get("button_reply") or interactive.get("list_reply") or {}
                    body = str(selected.get("title") or selected.get("id") or "[Interactive reply]")[:4096]
                else:
                    body = f"[{message_type or 'unsupported'} message]"
                customer = db.query(CrmCustomer).filter(
                    CrmCustomer.seller_id == connection.seller_id,
                    CrmCustomer.phone == wa_id,
                    CrmCustomer.merged_into_id.is_(None),
                ).first()
                if not customer:
                    customer = CrmCustomer(
                        seller_id=connection.seller_id,
                        name=contact_map.get(wa_id, "")[:120],
                        phone=wa_id,
                        channel="whatsapp",
                        lead_status="new",
                    )
                    db.add(customer)
                    db.flush()
                conversation = db.query(ChannelConversation).filter(
                    ChannelConversation.seller_id == connection.seller_id,
                    ChannelConversation.provider == "whatsapp",
                    ChannelConversation.external_thread_id == f"wa:{wa_id}",
                ).first()
                if not conversation:
                    conversation = ChannelConversation(
                        seller_id=connection.seller_id,
                        customer_id=customer.id,
                        provider="whatsapp",
                        external_thread_id=f"wa:{wa_id}",
                        participant_external_id=wa_id,
                        participant_name=contact_map.get(wa_id, "")[:100],
                        status="open",
                        unread_count=0,
                    )
                    db.add(conversation)
                    db.flush()
                else:
                    conversation.customer_id = customer.id
                    if contact_map.get(wa_id):
                        conversation.participant_name = contact_map[wa_id][:100]
                timestamp = message.get("timestamp")
                try:
                    message_time = datetime.fromtimestamp(int(timestamp), timezone.utc) if timestamp else datetime.now(timezone.utc)
                except (TypeError, ValueError, OverflowError):
                    message_time = datetime.now(timezone.utc)
                db.add(ChannelMessage(
                    conversation_id=conversation.id,
                    provider_message_id=message_id,
                    direction="inbound",
                    sender_external_id=wa_id,
                    recipient_external_id=phone_number_id,
                    body=body,
                    media=[],
                    status="received",
                    raw_event={"type": message_type},
                    provider_timestamp=message_time,
                ))
                conversation.unread_count += 1
                conversation.last_message_at = message_time
                event_key = f"inbound:{message_id}"[:160]
                db.add(ProviderWebhookEvent(
                    provider="whatsapp",
                    provider_event_id=event_key,
                    event_type="message.inbound",
                    payload={"message_id": message_id, "seller_id": connection.seller_id,
                             "conversation_id": conversation.id, "type": message_type},
                    status="processed",
                    processed_at=datetime.now(timezone.utc),
                ))
                stored += 1
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"received": True, "stored": 0, "duplicate": True}
    return {"received": True, "stored": stored}


@router.post("/public/orders/{token}/razorpay-order")
def create_public_razorpay_order(token: str, db: Session = Depends(get_db)):
    """Create a payment order from a public order token; capture is confirmed only by webhook."""
    order = _order_by_public_token(db, token)
    if order.payment_method == "cod":
        raise ValidationError("Cash-on-delivery orders cannot be converted to online payment")
    if order.payment_status in ("paid", "refunded", "refund_pending") or order.status in ("cancelled", "returned"):
        raise ValidationError("This order is not eligible for payment")
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise ValidationError("Online payment is not currently available")
    if order.total_paise <= 0:
        raise ValidationError("Order total must be greater than zero")
    if order.provider_order_id:
        return {"key_id": settings.razorpay_key_id, "provider_order_id": order.provider_order_id,
                "amount": order.total_paise, "currency": "INR", "order_number": order.number}
    try:
        response = httpx.post(
            "https://api.razorpay.com/v1/orders",
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            json={"amount": order.total_paise, "currency": "INR", "receipt": order.number,
                  "notes": {"mworigin_order_id": order.id, "mworigin_order_number": order.number}},
            timeout=15.0,
        )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ValidationError("Razorpay could not prepare this payment") from exc
    provider_order_id = str(data.get("id", ""))
    if not provider_order_id or data.get("amount") != order.total_paise or data.get("currency") != "INR":
        raise ValidationError("Razorpay returned an invalid payment order")
    order.provider_order_id = provider_order_id
    order.payment_method = "razorpay"
    order.payment_status = "pending"
    db.add(OrderEvent(order_id=order.id, event_type="payment.provider_order_created",
                      actor_role="system", note="Customer checkout prepared with Razorpay.",
                      meta={"provider_order_id": provider_order_id}))
    db.commit()
    return {"key_id": settings.razorpay_key_id, "provider_order_id": provider_order_id,
            "amount": order.total_paise, "currency": "INR", "order_number": order.number}


@router.post("/webhooks/delhivery")
async def delhivery_webhook(request: Request, db: Session = Depends(get_db)):
    """Accept only signed Delhivery tracking callbacks and persist each event once."""
    raw_body = await request.body()
    secret = settings.delhivery_webhook_secret
    signature = request.headers.get("x-delhivery-signature", "").removeprefix("sha256=").strip()
    if not secret or not signature:
        raise Forbidden("Delhivery callback authentication is not configured")
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise Forbidden("Invalid Delhivery callback signature")
    try:
        payload = await request.json()
    except ValueError as exc:
        raise ValidationError("Invalid Delhivery callback JSON") from exc
    if not isinstance(payload, dict):
        raise ValidationError("Invalid Delhivery callback payload")
    waybill = str(payload.get("waybill") or payload.get("awb") or "").strip()[:80]
    status_text = str(payload.get("status") or payload.get("Status") or "").strip()[:120]
    if not waybill or not status_text:
        raise ValidationError("Delhivery callback requires waybill and status")
    event_id = request.headers.get("x-delhivery-event-id", "").strip()
    event_id = (event_id or hashlib.sha256(raw_body).hexdigest())[:160]
    order = db.query(Order).filter(
        Order.courier == "Delhivery",
        or_(Order.tracking_number == waybill, Order.provider_return_id == waybill),
    ).with_for_update().first()
    is_return = bool(order and order.provider_return_id == waybill)
    record = ProviderWebhookEvent(
        provider="delhivery", provider_event_id=event_id,
        event_type="shipment.status", payload={
            "waybill": waybill, "status": status_text,
            "status_date": str(payload.get("status_date") or payload.get("StatusDateTime") or "")[:50],
        },
        order_id=order.id if order else None, status="received",
    )
    db.add(record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"received": True, "duplicate": True}
    if not order:
        record.status = "unmatched"
        record.error = "No order matches the Delhivery waybill"
    else:
        normalized = status_text.casefold()
        mapped = "delivered" if "deliver" in normalized else (
            "shipped" if any(term in normalized for term in ("transit", "dispatch", "pickup", "manifest")) else ""
        )
        if is_return:
            if mapped:
                if mapped == "delivered":
                    order.status = "returned"
                db.add(OrderEvent(
                    order_id=order.id,
                    event_type=f"shipment.return.{mapped}",
                    actor_role="system",
                    note=f"Authenticated Delhivery reverse-pickup callback: {status_text}",
                    meta={"provider": "delhivery", "return_waybill": waybill},
                ))
        elif mapped and order.status not in ("cancelled", "returned") and order.status != mapped:
            order.status = mapped
            if mapped == "delivered":
                order.delivered_at = datetime.now(timezone.utc)
            db.add(OrderEvent(
                order_id=order.id, event_type=f"shipment.{mapped}", actor_role="system",
                note=f"Authenticated Delhivery callback: {status_text}",
                meta={"provider": "delhivery", "waybill": waybill},
            ))
        record.status = "processed"
    record.processed_at = datetime.now(timezone.utc)
    db.commit()
    return {"received": True, "processed": record.status == "processed"}


@router.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request, db: Session = Depends(get_db)):
    """Authenticate, durably record, and idempotently reconcile Razorpay callbacks."""
    raw_body = await request.body()
    signature = request.headers.get("x-razorpay-signature", "")
    event_id = request.headers.get("x-razorpay-event-id", "").strip()
    try:
        payload = verify_razorpay_webhook(
            raw_body, signature, settings.razorpay_webhook_secret
        )
    except ProviderSignatureError as exc:
        raise Forbidden(str(exc)) from exc
    if not event_id or len(event_id) > 160:
        raise ValidationError("Razorpay event ID is required")

    event_type = str(payload.get("event", ""))[:100]
    payload_root = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
    payment = (payload_root.get("payment") or {}).get("entity", {})
    refund = (payload_root.get("refund") or {}).get("entity", {})
    if not isinstance(payment, dict):
        payment = {}
    if not isinstance(refund, dict):
        refund = {}
    if event_type.startswith("refund."):
        provider_payment_id = str(refund.get("payment_id", ""))
        order = db.query(Order).filter(
            Order.payment_method == "razorpay",
            Order.payment_reference == provider_payment_id,
        ).with_for_update().first() if provider_payment_id else None
        safe_payload = {
            "event": event_type, "refund_id": str(refund.get("id", ""))[:100],
            "payment_id": provider_payment_id[:100], "amount": refund.get("amount"),
            "status": str(refund.get("status", ""))[:30],
        }
        record = ProviderWebhookEvent(
            provider="razorpay", provider_event_id=event_id, event_type=event_type,
            payload=safe_payload, order_id=order.id if order else None, status="received",
        )
        db.add(record)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return {"received": True, "duplicate": True}
        amount = refund.get("amount")
        refund_id = str(refund.get("id", ""))
        valid = bool(
            order and refund_id and refund_id == order.provider_refund_id
            and isinstance(amount, int) and not isinstance(amount, bool)
            and amount == order.total_paise
            and str(refund.get("status", "")).lower() == "processed"
        )
        if event_type == "refund.processed" and valid:
            order.payment_status = "refunded"
            record.status = "processed"
            db.add(OrderEvent(
                order_id=order.id, event_type="payment.refunded", actor_role="system",
                note="Razorpay confirmed refund settlement.",
                meta={"provider": "razorpay", "refund_id": refund_id, "amount_paise": amount},
            ))
        elif (
            event_type in ("refund.failed", "refund.cancelled")
            and order and order.payment_status == "refund_pending"
            and refund_id and refund_id == order.provider_refund_id
        ):
            order.payment_status = "paid"
            order.provider_refund_id = ""
            record.status = "processed"
            db.add(OrderEvent(
                order_id=order.id, event_type="payment.refund_failed", actor_role="system",
                note="Razorpay reported that the refund did not settle; payment remains captured.",
                meta={"provider": "razorpay", "refund_id": refund_id, "provider_event": event_type},
            ))
        else:
            record.status = "ignored" if event_type != "refund.processed" else "rejected"
            if event_type == "refund.processed" and not valid:
                record.error = "Refund settlement did not match the pending refund"
        record.processed_at = datetime.now(timezone.utc)
        db.commit()
        return {"received": True, "processed": record.status == "processed"}

    notes = payment.get("notes") if isinstance(payment.get("notes"), dict) else {}
    order = None
    order_id = str(notes.get("mworigin_order_id") or notes.get("order_id") or "")
    order_number = str(notes.get("mworigin_order_number") or payment.get("receipt") or "")
    if order_id:
        order = db.query(Order).filter(Order.id == order_id).with_for_update().first()
    elif order_number:
        order = db.query(Order).filter(Order.number == order_number).with_for_update().first()
    elif payment.get("order_id"):
        order = db.query(Order).filter(Order.provider_order_id == str(payment.get("order_id"))).with_for_update().first()

    safe_payload = {
        "event": event_type, "payment_id": str(payment.get("id", ""))[:100],
        "razorpay_order_id": str(payment.get("order_id", ""))[:100],
        "amount": payment.get("amount"), "currency": str(payment.get("currency", ""))[:8],
        "status": str(payment.get("status", ""))[:30], "order_id": order.id if order else "",
    }
    record = ProviderWebhookEvent(
        provider="razorpay", provider_event_id=event_id, event_type=event_type,
        payload=safe_payload, order_id=order.id if order else None, status="received",
    )
    db.add(record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"received": True, "duplicate": True}
    if event_type != "payment.captured":
        record.status = "ignored"
        record.processed_at = datetime.now(timezone.utc)
        db.commit()
        return {"received": True, "processed": False}
    if not order:
        record.status = "unmatched"
        record.error = "No MWOrigin order mapping found"
        db.commit()
        return {"received": True, "processed": False, "reason": "order_not_found"}
    amount = payment.get("amount")
    currency = str(payment.get("currency", "")).upper()
    payment_status = str(payment.get("status", "")).lower()
    if (
        not payment.get("id") or not isinstance(amount, int) or isinstance(amount, bool)
        or amount != order.total_paise or currency != "INR" or payment_status != "captured"
        or not order.provider_order_id or str(payment.get("order_id", "")) != order.provider_order_id
    ):
        record.status = "rejected"
        record.error = "Payment amount, currency, or capture status did not match the order"
        db.commit()
        return {"received": True, "processed": False, "reason": "payment_mismatch"}
    if order.payment_status in ("refunded", "refund_pending"):
        record.status = "rejected"
        record.error = "Refund-pending or refunded order cannot be marked paid by a late callback"
    elif order.payment_status not in ("paid", "refund_pending", "refunded"):
        order.payment_status = "paid"
        order.payment_reference = str(payment.get("id", ""))[:120]
        db.add(OrderEvent(
            order_id=order.id, event_type="payment.captured", actor_role="system",
            note="Razorpay confirmed the captured payment.",
            meta={"provider": "razorpay", "provider_payment_id": order.payment_reference},
        ))
        record.status = "processed"
    else:
        record.status = "duplicate"
    record.processed_at = datetime.now(timezone.utc)
    db.commit()
    return {"received": True, "processed": record.status == "processed"}


@router.get("/public/orders/{token}/invoice", response_class=Response)
def public_invoice(token: str, db: Session = Depends(get_db)):
    order = _order_by_public_token(db, token)
    if order.payment_status != "paid":
        raise ValidationError("The invoice is available after the seller confirms receipt of payment")
    return Response(
        content=invoice_html(db, order),
        media_type="text/html",
        headers={
            "Cache-Control": "private, no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/public/orders/{token}/payment-reference", response_model=PublicOrderOut)
def submit_payment_reference(
    token: str,
    payload: OrderPaymentReferenceIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    limiter.check(client_key(request, "order_payment_reference"), 10, 3600)
    order = _order_by_public_token(db, token)
    if order.payment_method == "cod":
        raise ValidationError("Cash on delivery does not use a payment reference")
    if order.payment_status in ("paid", "refunded"):
        raise ValidationError("This order's payment can no longer be updated")
    if order.payment_status == "verification_pending" and order.payment_reference == payload.reference:
        _no_store(response)
        return public_order_out(db, order)
    order.payment_reference = payload.reference
    order.payment_reference_submitted_at = datetime.now(timezone.utc)
    order.payment_status = "verification_pending"
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="payment.reference_submitted",
            actor_role="customer",
            note="Buyer submitted a payment reference for seller review.",
            meta={"reference_submitted": True},
        )
    )
    db.commit()
    _no_store(response)
    return public_order_out(db, order)


@router.post("/public/orders/{token}/delivery-confirmation", response_model=PublicOrderOut)
def confirm_delivery(
    token: str,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    limiter.check(client_key(request, "order_delivery_confirmation"), 10, 3600)
    order = _order_by_public_token(db, token)
    if order.status == "delivered":
        _no_store(response)
        return public_order_out(db, order)
    if order.status != "shipped":
        raise ValidationError("Delivery can only be confirmed after the seller marks the order shipped")
    now = datetime.now(timezone.utc)
    order.status = "delivered"
    order.delivered_at = now
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="order.delivery_confirmed",
            actor_role="customer",
            note="Customer confirmed receipt of the order.",
            meta={"status": "delivered"},
        )
    )
    from app.services.trust_engine import record_order_status

    record_order_status(
        db,
        order,
        "shipment.delivered",
        "verified",
        "Customer confirmed receipt of the order.",
        {"confirmation": "customer"},
        None,
    )
    db.commit()
    _no_store(response)
    return public_order_out(db, order)


@router.post(
    "/public/orders/{token}/complaints",
    response_model=OrderComplaintOut,
    status_code=201,
)
def create_order_complaint(
    token: str,
    request: Request,
    response: Response,
    category: str = Form(..., max_length=30),
    description: str = Form(..., min_length=10, max_length=3000),
    evidence_files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
):
    limiter.check(client_key(request, "order_complaint"), 5, 3600)
    order = _order_by_public_token(db, token)
    if order.status in ("cancelled", "returned"):
        raise ValidationError("Complaints cannot be opened for cancelled or returned orders")
    if category not in {"damaged", "missing", "wrong_item", "not_received", "other"}:
        raise ValidationError("Choose a valid complaint category")
    if len(evidence_files) > 5:
        raise ValidationError("You can attach up to 5 evidence images")
    uploads = [read_complaint_upload(file) for file in evidence_files]

    complaint = OrderComplaint(
        order_id=order.id,
        category=category,
        description=description.strip(),
        status="open",
    )
    db.add(complaint)
    db.flush()
    complaint.evidence_keys = [
        save_complaint_evidence(data, content_type, complaint.id)
        for data, content_type in uploads
    ]
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="complaint.opened",
            actor_role="customer",
            note="Customer opened a delivery or product complaint.",
            meta={"complaint_id": complaint.id, "category": complaint.category},
        )
    )
    db.commit()
    db.refresh(complaint)
    _no_store(response)
    return _complaint_out(complaint, order)


@router.get(
    "/public/orders/{token}/complaints/{complaint_id}/evidence/{index}",
    response_class=Response,
)
def complaint_evidence(
    token: str,
    complaint_id: str,
    index: int,
    db: Session = Depends(get_db),
):
    order = _order_by_public_token(db, token)
    complaint = db.get(OrderComplaint, complaint_id)
    if not complaint or complaint.order_id != order.id:
        raise NotFound("Complaint evidence not found")
    keys = complaint.evidence_keys or []
    if index < 0 or index >= len(keys):
        raise NotFound("Complaint evidence not found")
    content, content_type, suffix = read_complaint_evidence(keys[index], complaint.id)
    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'inline; filename="evidence{suffix}"',
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/account/orders", response_model=Page[OrderOut])
def my_orders(
    user: CurrentUser,
    db: Session = Depends(get_db),
    status: str | None = Query(default=None, max_length=30),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
):
    _require_customer(user)
    query = db.query(Order).filter(
        or_(
            Order.customer_user_id == user.id,
            and_(Order.customer_user_id.is_(None), Order.customer_email == user.email),
        )
    )
    if status:
        query = query.filter(Order.status == status)
    query = query.order_by(Order.placed_at.desc())
    rows, total = paginate(query, page, page_size)
    from app.services.commerce import order_out

    items = []
    for row in rows:
        item = order_out(db, row)
        item.internal_notes = ""
        items.append(item)
    return Page[OrderOut](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, math.ceil(total / page_size)),
    )


@router.get("/public/sites/{slug}/orders", response_model=Page[OrderOut])
def my_site_orders(
    slug: str,
    user: OptionalUser,
    db: Session = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
):
    if not user:
        raise Forbidden("Sign in to view your orders")
    _require_customer(user)
    website = _published_website(db, slug)
    query = (
        db.query(Order)
        .filter(
            Order.seller_id == website.seller_id,
            or_(
                Order.customer_user_id == user.id,
                and_(Order.customer_user_id.is_(None), Order.customer_email == user.email),
            ),
        )
        .order_by(Order.placed_at.desc())
    )
    rows, total = paginate(query, page, page_size)
    from app.services.commerce import order_out

    items = []
    for row in rows:
        item = order_out(db, row)
        item.internal_notes = ""
        items.append(item)
    return Page[OrderOut](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, math.ceil(total / page_size)),
    )
