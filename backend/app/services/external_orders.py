import secrets
from datetime import timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import NotFound, ValidationError
from app.core.utils import utcnow
from app.models import (
    AdConversion,
    ExternalCheckoutReferral,
    ExternalOrderEvent,
    Order,
    OrderEvent,
    OrderItem,
    Product,
    ProductVariant,
    Seller,
    SellerWebsite,
    User,
)
from app.schemas.models import ExternalOrderEventIn, ExternalOrderTrackingOut, ExternalOrderTrackingEventOut
from app.services.commerce import order_number
from app.services.trust_engine import record_order_created, record_order_status
from app.services.advertising import record_ad_conversion
from app.services.notifications import notify

EVENT_ORDER_STATUS = {
    "order_confirmed": "confirmed",
    "order_paid": "confirmed",
    "payment_received": "confirmed",
    "order_shipped": "shipped",
    "order_delivered": "delivered",
    "order_cancelled": "cancelled",
    "order_failed": "cancelled",
}
EVENT_PAYMENT_STATUS = {
    "order_confirmed": "pending",
    "order_paid": "paid",
    "payment_received": "paid",
    "order_shipped": "paid",
    "order_delivered": "paid",
    "order_failed": "failed",
}
ORDER_STATUS_LABELS = {
    "redirected": "Redirected to supplier",
    "pending": "Waiting for supplier",
    "confirmed": "Supplier confirmed order",
    "packed": "Supplier packed order",
    "shipped": "Supplier shipped order",
    "delivered": "Delivered",
    "cancelled": "Cancelled",
    "returned": "Returned",
}


def checkout_target(
    seller: Seller | None, website: SellerWebsite | None, product: Product | None = None
) -> tuple[str, str, str]:
    if website and website.checkout_url:
        return "external", website.checkout_label or "Buy from supplier", website.checkout_url
    if website and website.mode == "external" and website.external_url:
        return "external", website.checkout_label or "Buy from supplier", website.external_url
    if website and website.mode == "minuteway" and website.accept_orders:
        return "minuteway", "Buy on MinuteWay website", f"/site/{website.slug}"
    if seller and seller.website_url:
        return "external", "Buy from supplier", seller.website_url
    return "enquiry", "Send enquiry", ""


def _with_params(url: str, params: dict[str, str]) -> str:
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    query.extend(params.items())
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def create_referral(
    db: Session,
    *,
    seller: Seller,
    website: SellerWebsite | None,
    product: Product | None,
    user: User | None,
    quantity: int = 1,
    variant_id: str | None = None,
    return_url: str | None = None,
) -> ExternalCheckoutReferral:
    mode, label, base_url = checkout_target(seller, website, product)
    if mode == "enquiry" or not base_url:
        raise ValidationError(
            "This seller has not connected a checkout. Send an enquiry instead."
        )

    variant = None
    if product and variant_id:
        variant = (
            db.query(ProductVariant)
            .filter(ProductVariant.id == variant_id, ProductVariant.product_id == product.id)
            .first()
        )
        if not variant:
            raise ValidationError("Variant not found")

    minimum = variant.moq if variant else (product.moq if product else 1)
    quantity = max(1, quantity, minimum)
    unit_price = variant.price_paise if variant else (product.price_paise if product else 0)
    total_paise = unit_price * quantity

    code = f"MW-REF-{secrets.token_hex(5).upper()}"
    params = {"mw_ref": code, "mw_source": "minuteway"}
    if product:
        params["mw_product"] = product.id
        params["mw_qty"] = str(quantity)
    if variant:
        params["mw_variant"] = variant.id
    if return_url:
        clean_return = return_url.rstrip("/")
        if clean_return.endswith("/external-orders"):
            params["mw_return"] = f"{clean_return}/{code}"
        else:
            separator = "&" if "?" in return_url else "?"
            params["mw_return"] = f"{return_url}{separator}ref={code}"

    referral = ExternalCheckoutReferral(
        code=code,
        seller_id=seller.id,
        website_id=website.id if website else None,
        product_id=product.id if product else None,
        customer_user_id=user.id if user else None,
        checkout_mode=mode,
        checkout_label=label,
        destination_url=_with_params(base_url, params),
        product_name=product.name if product else "",
        quantity=quantity,
        variant_name=variant.name if variant else "",
        total_paise=total_paise,
        currency="INR",
        status="redirected",
        payment_status="pending",
        expires_at=utcnow() + timedelta(days=7),
        meta={"return_url": return_url or "", "unit_price_paise": unit_price},
    )
    db.add(referral)
    db.commit()
    db.refresh(referral)
    return referral


def _order_status_for(event: str, requested: str | None, current: str) -> str:
    if requested:
        return requested
    if event == "order_updated":
        return current
    return EVENT_ORDER_STATUS.get(event, current)


def _payment_status_for(event: str, requested: str | None, current: str) -> str:
    if requested:
        return requested
    if event == "order_updated":
        return current
    return EVENT_PAYMENT_STATUS.get(event, current)


_STATUS_RANK = {
    "pending": 0,
    "confirmed": 1,
    "packed": 2,
    "shipped": 3,
    "delivered": 4,
}
_TERMINAL_STATUSES = {"cancelled", "returned"}


def _monotonic_order_status(current: str, requested: str) -> str:
    if current in _TERMINAL_STATUSES:
        if requested != current:
            raise ValidationError(
                f"Terminal external order state {current} cannot regress or change"
            )
        return current
    if requested not in _STATUS_RANK and requested not in _TERMINAL_STATUSES:
        return current
    if requested in _TERMINAL_STATUSES:
        return requested
    if _STATUS_RANK[requested] < _STATUS_RANK.get(current, 0):
        raise ValidationError(
            f"External order state cannot move backward from {current} to {requested}"
        )
    return requested


def _monotonic_payment_status(current: str, requested: str) -> str:
    if requested not in {"pending", "paid", "cod_pending", "refunded", "failed"}:
        return current
    if current == "refunded":
        if requested != "refunded":
            raise ValidationError("Refunded external payment state cannot regress")
        return current
    if current == "paid" and requested in {"pending", "cod_pending", "failed"}:
        raise ValidationError(
            f"Paid external payment state cannot move to {requested}"
        )
    return requested


def record_event(
    db: Session, *, seller: Seller, payload: ExternalOrderEventIn, signature_verified: bool
) -> tuple[ExternalCheckoutReferral, ExternalOrderEvent, bool]:
    referral = (
        db.query(ExternalCheckoutReferral)
        .filter(
            ExternalCheckoutReferral.code == payload.referral_id,
            ExternalCheckoutReferral.seller_id == seller.id,
        )
        .first()
    )
    if not referral:
        raise NotFound("Referral not found for this supplier")

    occurred_at = payload.occurred_at or utcnow()
    if occurred_at.tzinfo is None:
        occurred_at = occurred_at.replace(tzinfo=timezone.utc)
    else:
        occurred_at = occurred_at.astimezone(timezone.utc)
    if settings.environment.strip().lower() in {"prod", "production"}:
        age_seconds = (utcnow() - occurred_at).total_seconds()
        max_age = max(60, settings.external_order_event_max_age_seconds)
        if age_seconds < -300 or age_seconds > max_age:
            raise ValidationError(
                "External order event timestamp is outside the accepted replay window"
            )
    event_key = payload.event_id or (
        f"{payload.supplier_order_id}:{payload.event}:{occurred_at.isoformat()}"
    )
    existing = (
        db.query(ExternalOrderEvent)
        .filter(
            ExternalOrderEvent.referral_id == referral.id,
            ExternalOrderEvent.event_key == event_key,
        )
        .first()
    )
    if existing:
        return referral, existing, True

    latest_event = (
        db.query(ExternalOrderEvent)
        .filter(ExternalOrderEvent.referral_id == referral.id)
        .order_by(
            ExternalOrderEvent.occurred_at.desc(),
            ExternalOrderEvent.created_at.desc(),
        )
        .first()
    )
    if latest_event:
        latest_at = latest_event.occurred_at
        if latest_at.tzinfo is None:
            latest_at = latest_at.replace(tzinfo=timezone.utc)
        else:
            latest_at = latest_at.astimezone(timezone.utc)
        if occurred_at < latest_at:
            raise ValidationError(
                "External order event is older than the latest supplier event"
            )

    order_status = _order_status_for(payload.event, payload.status, referral.status)
    payment_status = _payment_status_for(payload.event, payload.payment_status, referral.payment_status)
    amount_paise = payload.amount_paise if payload.amount_paise is not None else referral.total_paise

    order = db.get(Order, referral.order_id) if referral.order_id else None
    if not order:
        order = Order(
            number=order_number(),
            public_token=secrets.token_urlsafe(24),
            seller_id=referral.seller_id,
            website_id=referral.website_id,
            customer_user_id=referral.customer_user_id,
            status=order_status if order_status in {"pending", "confirmed", "packed", "shipped", "delivered", "cancelled", "returned"} else "pending",
            payment_status=payment_status,
            payment_method="external",
            customer_name=(payload.customer_name or "").strip(),
            customer_email=(payload.customer_email or "").strip().lower(),
            customer_phone=(payload.customer_phone or "").strip(),
            subtotal_paise=amount_paise,
            total_paise=amount_paise,
            notes=f"External supplier checkout · referral {referral.code}",
            source="external",
            placed_at=occurred_at,
        )
        if not order.customer_name and referral.customer_user_id:
            customer = db.get(User, referral.customer_user_id)
            order.customer_name = customer.name if customer else ""
            order.customer_email = customer.email if customer else ""
            order.customer_phone = customer.phone if customer else ""
        db.add(order)
        db.flush()
        if referral.product_id:
            product = db.get(Product, referral.product_id)
            if product:
                unit_price = amount_paise // max(1, referral.quantity)
                db.add(
                    OrderItem(
                        order_id=order.id,
                        product_id=product.id,
                        product_name=product.name,
                        sku=product.sku,
                        unit=product.unit,
                        quantity=referral.quantity,
                        unit_price_paise=unit_price,
                        line_total_paise=amount_paise,
                    )
                )
        record_order_created(db, order)
    else:
        order.status = _monotonic_order_status(order.status, order_status or order.status)
        order.payment_status = _monotonic_payment_status(
            order.payment_status,
            payment_status or order.payment_status,
        )
        if amount_paise:
            order.subtotal_paise = amount_paise
            order.total_paise = amount_paise
        if payload.courier:
            order.courier = payload.courier
        if payload.tracking_number:
            order.tracking_number = payload.tracking_number
        if payload.tracking_url:
            order.tracking_url = payload.tracking_url

    order_status = order.status
    payment_status = order.payment_status

    if order_status == "confirmed" and not order.confirmed_at:
        order.confirmed_at = occurred_at
    if order_status == "shipped" and not order.shipped_at:
        order.shipped_at = occurred_at
    if order_status == "delivered" and not order.delivered_at:
        order.delivered_at = occurred_at
    if order_status == "cancelled" and not order.cancelled_at:
        order.cancelled_at = occurred_at

    event = ExternalOrderEvent(
        referral_id=referral.id,
        event_key=event_key,
        event_type=payload.event,
        supplier_order_id=payload.supplier_order_id,
        order_status=order_status,
        payment_status=payment_status,
        total_paise=amount_paise,
        currency=payload.currency.upper(),
        occurred_at=occurred_at,
        signature_verified=signature_verified,
        payload=payload.model_dump(mode="json"),
    )
    db.add(event)
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type=f"external.{payload.event}",
            actor_role="supplier",
            note=f"Supplier reported {payload.event.replace('_', ' ')}",
            meta={
                "referral_id": referral.code,
                "supplier_order_id": payload.supplier_order_id,
                "signature_verified": signature_verified,
            },
        )
    )

    if payment_status == "paid":
        record_order_status(
            db,
            order,
            "payment.supplier_reported",
            "pending",
            "Payment was reported by the authenticated supplier.",
            {
                "payment_status": payment_status,
                "payment_method": "external",
                "evidence_source": "supplier_reported",
                "supplier_order_id": payload.supplier_order_id,
                "signature_verified": signature_verified,
                "independent_verification": False,
            },
        )

    referral.order_id = order.id
    referral.status = order.status
    referral.payment_status = payment_status
    referral.supplier_order_id = payload.supplier_order_id
    referral.total_paise = amount_paise
    referral.currency = payload.currency.upper()
    referral.last_event_at = occurred_at

    if order.status in {"confirmed", "packed", "shipped", "delivered"}:
        attributed_referral = db.query(AdConversion).filter(
            AdConversion.referral_id == referral.id,
            AdConversion.conversion_type == "referral",
        ).first()
        if attributed_referral:
            record_ad_conversion(
                db,
                click_event_id=attributed_referral.click_event_id,
                conversion_type="order",
                seller_id=referral.seller_id,
                product_ids={referral.product_id} if referral.product_id else set(),
                order_id=order.id,
                value_paise=order.total_paise,
                evidence_status="supplier_reported",
            )

    if referral.customer_user_id:
        notify(
            db,
            referral.customer_user_id,
            "external_order.updated",
            "Supplier order updated",
            f"{referral.product_name or 'Your order'} · {ORDER_STATUS_LABELS.get(referral.status, referral.status)}",
            f"/external-orders/{referral.code}",
        )

    db.commit()
    db.refresh(referral)
    db.refresh(event)
    return referral, event, False


def tracking_payload(db: Session, referral: ExternalCheckoutReferral) -> ExternalOrderTrackingOut:
    seller = db.get(Seller, referral.seller_id)
    order = db.get(Order, referral.order_id) if referral.order_id else None
    events = (
        db.query(ExternalOrderEvent)
        .filter(ExternalOrderEvent.referral_id == referral.id)
        .order_by(ExternalOrderEvent.occurred_at, ExternalOrderEvent.created_at)
        .all()
    )
    return ExternalOrderTrackingOut(
        referral_id=referral.code,
        status=order.status if order else referral.status,
        checkout_mode=referral.checkout_mode,
        checkout_label=referral.checkout_label,
        seller_name=seller.business_name if seller else "",
        product_id=referral.product_id,
        product_name=referral.product_name,
        quantity=referral.quantity,
        variant_name=referral.variant_name,
        total_paise=order.total_paise if order else referral.total_paise,
        currency=referral.currency,
        supplier_order_id=referral.supplier_order_id,
        order_number=order.number if order else "",
        order_status=order.status if order else referral.status,
        payment_status=order.payment_status if order else referral.payment_status,
        created_at=referral.created_at,
        last_event_at=referral.last_event_at,
        events=[
            ExternalOrderTrackingEventOut(
                event_type=row.event_type,
                order_status=row.order_status,
                payment_status=row.payment_status,
                occurred_at=row.occurred_at,
                created_at=row.created_at,
            )
            for row in events
        ],
    )
