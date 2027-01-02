import csv
import html
import io
import httpx
import math
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from fastapi.responses import RedirectResponse
from urllib.parse import urlparse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.config import settings
from app.core.deps import CurrentSeller, CurrentUser
from app.core.errors import NotFound, ServiceUnavailable, ValidationError
from app.core.utils import paginate, utcnow
from app.models import CreditNote, IntegrationConnection, InventoryMovement, Order, OrderComplaint, OrderEvent, OrderItem, Product, SellerWebsite
from app.schemas.models import (
    InventoryAdjustIn,
    InventoryMovementOut,
    InventoryRowOut,
    InventoryUpdateIn,
    OrderOut,
    OrderComplaintUpdateIn,
    OrderUpdateIn,
    OrderVerifyIn,
    Page,
)
from app.services import apps as app_service
from app.services import audit, webhooks
from app.services.commerce import invoice_html, order_out
from app.services.storage import save_image
from app.services.trust_engine import record_order_status

router = APIRouter(prefix="/seller", tags=["seller commerce"])


def _owned_order(db: Session, seller_id: str, order_id: str) -> Order:
    order = db.get(Order, order_id)
    if not order or order.seller_id != seller_id:
        raise NotFound("Order not found")
    return order


def _owned_product(db: Session, seller_id: str, product_id: str) -> Product:
    product = db.get(Product, product_id)
    if not product or product.seller_id != seller_id:
        raise NotFound("Product not found")
    return product


def _inventory_row(product: Product) -> InventoryRowOut:
    return InventoryRowOut(
        product_id=product.id,
        name=product.name,
        sku=product.sku,
        unit=product.unit,
        status=product.status,
        stock_status=product.stock_status,
        track_inventory=product.track_inventory,
        stock_quantity=product.stock_quantity,
        low_stock=product.track_inventory and product.stock_quantity <= 5,
        updated_at=product.updated_at,
    )


@router.get("/orders", response_model=Page[OrderOut])
def list_orders(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
    status: str | None = Query(default=None, max_length=30),
    source: str | None = Query(default=None, max_length=20),
    website_id: str | None = Query(default=None, max_length=36),
    q: str | None = Query(default=None, max_length=120),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    updated_since: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
):
    query = db.query(Order).filter(Order.seller_id == seller.id)
    if status:
        query = query.filter(Order.status == status)
    if source:
        query = query.filter(Order.source == source)
    if website_id:
        query = query.filter(Order.website_id == website_id)
    if date_from:
        query = query.filter(Order.placed_at >= datetime.combine(date_from, time.min, tzinfo=timezone.utc))
    if date_to:
        query = query.filter(Order.placed_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc))
    if updated_since:
        query = query.filter(Order.updated_at >= updated_since)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Order.number.ilike(term),
                Order.customer_name.ilike(term),
                Order.customer_phone.ilike(term),
                Order.tracking_number.ilike(term),
            )
        )
    query = query.order_by(Order.placed_at.desc())
    rows, total = paginate(query, page, page_size)
    return Page[OrderOut](
        items=[order_out(db, row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, math.ceil(total / page_size)),
    )


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: str, seller: CurrentSeller, db: Session = Depends(get_db)):
    return order_out(db, _owned_order(db, seller.id, order_id))


@router.post("/orders/{order_id}/payment-link")
def create_order_payment_link(
    order_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    """Prepare a seller-owned UPI payment link; the seller still reconciles payment."""
    order = _owned_order(db, seller.id, order_id)
    if order.payment_status in ("paid", "refunded"):
        raise ValidationError("This order's payment is already closed")
    if order.status in ("cancelled", "returned"):
        raise ValidationError("A cancelled or returned order cannot be paid")
    website = (
        db.query(SellerWebsite)
        .filter(SellerWebsite.seller_id == seller.id, SellerWebsite.status == "published")
        .first()
    )
    if not website or not website.upi_id:
        raise ValidationError("Publish your website and configure your UPI ID before sending a payment link")
    if order.total_paise <= 0:
        raise ValidationError("A payment link requires an order total greater than zero")
    if order.payment_method == "upi" and order.payment_status == "verification_pending":
        return {
            "url": f"/site/{website.slug}/order/{order.public_token}",
            "order_number": order.number,
            "total_paise": order.total_paise,
            "payment_method": "upi",
        }

    order.payment_reference = ""
    order.payment_reference_submitted_at = None
    order.payment_method = "upi"
    order.payment_status = "pending"
    if not order.website_id:
        order.website_id = website.id
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="payment.link_created",
            actor_role="seller",
            note="Seller generated a UPI payment link for this order.",
            meta={"amount_paise": order.total_paise, "payment_method": "upi"},
        )
    )
    audit.record(
        db,
        user,
        "order.payment_link_created",
        "order",
        order.id,
        {"amount_paise": order.total_paise, "payment_method": "upi"},
    )
    db.commit()
    db.refresh(order)
    return {
        "url": f"/site/{website.slug}/order/{order.public_token}",
        "order_number": order.number,
        "total_paise": order.total_paise,
        "payment_method": "upi",
    }


@router.post("/orders/{order_id}/razorpay-order")
def create_razorpay_order(
    order_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    """Create a Razorpay order; payment is not complete until a signed webhook arrives."""
    order = db.query(Order).filter(Order.id == order_id, Order.seller_id == seller.id).with_for_update().first()
    if not order:
        raise NotFound("Order not found")
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise ServiceUnavailable("Razorpay is not configured for this environment")
    if order.payment_status in ("paid", "refunded") or order.status in ("cancelled", "returned"):
        raise ValidationError("This order is not eligible for payment")
    if order.total_paise <= 0:
        raise ValidationError("A payment requires an order total greater than zero")
    if order.provider_order_id:
        return {
            "key_id": settings.razorpay_key_id,
            "provider_order_id": order.provider_order_id,
            "amount": order.total_paise,
            "currency": "INR",
            "order_number": order.number,
        }
    try:
        response = httpx.post(
            "https://api.razorpay.com/v1/orders",
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            json={
                "amount": order.total_paise,
                "currency": "INR",
                "receipt": order.number,
                "notes": {
                    "mworigin_order_id": order.id,
                    "mworigin_order_number": order.number,
                    "seller_id": seller.id,
                },
            },
            timeout=15.0,
        )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ServiceUnavailable("Razorpay could not create the payment order") from exc
    provider_order_id = str(data.get("id", ""))
    if not provider_order_id or data.get("amount") != order.total_paise or data.get("currency") != "INR":
        raise ServiceUnavailable("Razorpay returned an invalid payment order")
    order.provider_order_id = provider_order_id
    order.payment_method = "razorpay"
    order.payment_status = "pending"
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="payment.provider_order_created",
            actor_role="seller",
            note="Razorpay payment order created; awaiting authenticated capture.",
            meta={"provider": "razorpay", "provider_order_id": provider_order_id},
        )
    )
    audit.record(
        db, user, "order.razorpay_order_created", "order", order.id,
        {"provider_order_id": provider_order_id, "amount_paise": order.total_paise},
    )
    db.commit()
    return {
        "key_id": settings.razorpay_key_id,
        "provider_order_id": provider_order_id,
        "amount": order.total_paise,
        "currency": "INR",
        "order_number": order.number,
    }


@router.post("/orders/{order_id}/refund")
def refund_razorpay_order(
    order_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    """Request a full refund; only refund.processed webhook marks it settled."""
    order = db.query(Order).filter(
        Order.id == order_id, Order.seller_id == seller.id
    ).with_for_update().first()
    if not order:
        raise NotFound("Order not found")
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise ServiceUnavailable("Razorpay is not configured for this environment")
    if order.payment_status == "refund_pending" and order.provider_refund_id:
        return {"status": "refund_pending", "refund_id": order.provider_refund_id,
                "amount_paise": order.total_paise}
    if order.payment_method != "razorpay" or order.payment_status != "paid" or not order.payment_reference:
        raise ValidationError("Only a captured Razorpay payment can be refunded")
    try:
        response = httpx.post(
            f"https://api.razorpay.com/v1/payments/{order.payment_reference}/refund",
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            json={"amount": order.total_paise, "speed": "normal"},
            timeout=15.0,
        )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ServiceUnavailable("Razorpay refund request failed; check provider status before retrying") from exc
    refund_id = str(data.get("id", ""))
    if not refund_id or data.get("amount") != order.total_paise:
        raise ServiceUnavailable("Razorpay returned an invalid refund response")
    order.provider_refund_id = refund_id
    order.payment_status = "refund_pending"
    db.add(OrderEvent(
        order_id=order.id, event_type="payment.refund_requested", actor_role="seller",
        note="Full refund requested from Razorpay; awaiting settlement callback.",
        meta={"provider": "razorpay", "refund_id": refund_id, "amount_paise": order.total_paise},
    ))
    audit.record(
        db, user, "order.razorpay_refund_requested", "order", order.id,
        {"refund_id": refund_id, "amount_paise": order.total_paise},
    )
    db.commit()
    return {"status": "refund_pending", "refund_id": refund_id, "amount_paise": order.total_paise}


def _shiprocket_order_payload(db: Session, order: Order) -> tuple[dict, list[dict]]:
    order_items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
    items = [
        {
            "name": row.product_name,
            "sku": row.sku or row.product_id,
            "units": row.quantity,
            "selling_price": round(row.line_total_paise / 100, 2),
        }
        for row in order_items
    ]
    return (
        {
            "number": order.number,
            "order_date": order.placed_at.isoformat(),
            "customer_name": order.customer_name,
            "address": order.shipping_address,
            "city": order.shipping_city,
            "state": order.shipping_state,
            "pincode": order.shipping_pincode,
            "email": order.customer_email,
            "phone": order.customer_phone,
            "payment_status": order.payment_status,
            "payment_method": order.payment_method,
            "subtotal_rupees": round(order.subtotal_paise / 100, 2),
            "total_rupees": round(order.total_paise / 100, 2),
        },
        items,
    )


@router.post("/orders/{order_id}/shiprocket/book")
def book_shiprocket_shipment(
    order_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(Order.id == order_id, Order.seller_id == seller.id).with_for_update().first()
    if not order:
        raise NotFound("Order not found")
    if order.status in ("cancelled", "returned", "delivered"):
        raise ValidationError("This order cannot be booked for shipment")
    if order.payment_method != "cod" and order.payment_status != "paid":
        raise ValidationError("Confirm prepaid payment before booking the shipment")
    if order.provider_shipment_id and order.tracking_number:
        return {
            "shipment_id": order.provider_shipment_id,
            "awb": order.tracking_number,
            "courier": order.courier,
            "tracking_url": order.tracking_url,
        }
    from app.services import shiprocket

    order_data, item_data = _shiprocket_order_payload(db, order)
    connection = db.query(IntegrationConnection).filter(
        IntegrationConnection.seller_id == seller.id,
        IntegrationConnection.provider == "shiprocket",
        IntegrationConnection.status == "configured",
    ).first()
    pickup_location = str((connection.config or {}).get("pickup_location", "Primary")) if connection else "Primary"
    if not order.provider_shipment_id:
        created = shiprocket.create_shipment(
            order_data, item_data, pickup_location, db=db, seller_id=seller.id
        )
        shipment_id = (created.get("shipment_id") or (created.get("data") or {}).get("shipment_id"))
        if not shipment_id:
            raise ServiceUnavailable("Shiprocket did not return a shipment ID")
        order.provider_shipment_id = str(shipment_id)
        db.add(
            OrderEvent(
                order_id=order.id,
                event_type="shipment.provider_created",
                actor_role="seller",
                note="Shiprocket shipment created; awaiting AWB assignment.",
                meta={"provider": "shiprocket", "shipment_id": str(shipment_id)},
            )
        )
        db.commit()
    assigned = shiprocket.assign_awb(int(order.provider_shipment_id), db=db, seller_id=seller.id)
    data = assigned.get("response") or assigned.get("data") or assigned
    if isinstance(data.get("data"), dict):
        data = data["data"]
    awb = str(data.get("awb_code") or data.get("awb") or "")
    if not awb:
        raise ServiceUnavailable("Shiprocket has not assigned an AWB yet; retry the booking action")
    order.tracking_number = awb
    order.courier = str(data.get("courier_name") or "Shiprocket")[:80]
    order.tracking_url = str(data.get("tracking_url") or "")[:400]
    order.status = "shipped"
    order.shipped_at = datetime.now(timezone.utc)
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="order.shipped",
            actor_role="seller",
            note="Shiprocket AWB assigned and shipment marked shipped.",
            meta={"provider": "shiprocket", "awb": awb, "courier": order.courier},
        )
    )
    record_order_status(
        db, order, "shipment.shipped", "verified",
        "Shiprocket returned an AWB for this shipment.",
        {"provider": "shiprocket", "awb": awb}, user.id,
    )
    audit.record(db, user, "order.shiprocket_booked", "order", order.id, {"awb": awb})
    db.commit()
    return {
        "shipment_id": order.provider_shipment_id,
        "awb": order.tracking_number,
        "courier": order.courier,
        "tracking_url": order.tracking_url,
    }


@router.post("/orders/{order_id}/shiprocket/refresh-tracking")
def refresh_shiprocket_tracking(
    order_id: str,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(Order.id == order_id, Order.seller_id == seller.id).with_for_update().first()
    if not order:
        raise NotFound("Order not found")
    if not order.tracking_number:
        raise ValidationError("This order has no Shiprocket AWB to track")
    from app.services import shiprocket

    result = shiprocket.track_awb(order.tracking_number, db=db, seller_id=seller.id)
    tracking = result.get("tracking_data") or result.get("data") or result
    shipment_track = tracking.get("shipment_track") or []
    current = shipment_track[0] if shipment_track else {}
    status_text = str(
        tracking.get("shipment_status") or current.get("current_status") or ""
    ).lower()
    mapped = "delivered" if "deliver" in status_text else (
        "shipped" if any(term in status_text for term in ("transit", "out for", "picked", "manifest")) else ""
    )
    if mapped and order.status != mapped and order.status not in ("cancelled", "returned"):
        order.status = mapped
        if mapped == "delivered":
            order.delivered_at = datetime.now(timezone.utc)
        db.add(
            OrderEvent(
                order_id=order.id,
                event_type=f"shipment.{mapped}",
                actor_role="system",
                note=f"Shiprocket tracking update: {status_text[:180]}",
                meta={"provider": "shiprocket", "awb": order.tracking_number},
            )
        )
        record_order_status(
            db, order, f"shipment.{mapped}", "verified",
            f"Shiprocket tracking status: {status_text[:180]}",
            {"provider": "shiprocket", "awb": order.tracking_number}, None,
        )
        db.commit()
    return {"awb": order.tracking_number, "provider_status": status_text, "order_status": order.status}


@router.post("/orders/{order_id}/shiprocket/return")
def create_shiprocket_return(
    order_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(Order.id == order_id, Order.seller_id == seller.id).with_for_update().first()
    if not order:
        raise NotFound("Order not found")
    if order.status not in ("shipped", "delivered"):
        raise ValidationError("A return pickup can only be requested for a shipped or delivered order")
    if order.provider_return_id:
        return {"return_id": order.provider_return_id, "status": "already_requested"}
    from app.services import shiprocket

    order_data, item_data = _shiprocket_order_payload(db, order)
    connection = db.query(IntegrationConnection).filter(
        IntegrationConnection.seller_id == seller.id,
        IntegrationConnection.provider == "shiprocket",
        IntegrationConnection.status == "configured",
    ).first()
    pickup_location = str((connection.config or {}).get("pickup_location", "Primary")) if connection else "Primary"
    result = shiprocket.create_return(
        order_data, item_data, pickup_location, db=db, seller_id=seller.id
    )
    return_id = str(result.get("order_id") or result.get("shipment_id") or (result.get("data") or {}).get("order_id") or "")
    if not return_id:
        raise ServiceUnavailable("Shiprocket did not return a return-shipment reference")
    order.provider_return_id = return_id
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="shipment.return_requested",
            actor_role="seller",
            note="Return pickup requested through Shiprocket.",
            meta={"provider": "shiprocket", "return_id": return_id},
        )
    )
    audit.record(db, user, "order.shiprocket_return_requested", "order", order.id, {"return_id": return_id})
    db.commit()
    return {"return_id": return_id, "status": "requested"}


@router.post("/orders/{order_id}/credit-notes", status_code=201)
def issue_credit_note(
    order_id: str,
    payload: dict,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(
        Order.id == order_id, Order.seller_id == seller.id
    ).with_for_update().first()
    if not order:
        raise NotFound("Order not found")
    if order.payment_status not in ("paid", "refunded"):
        raise ValidationError("A credit note can be issued only against a paid invoice")
    reason = str(payload.get("reason", "")).strip()
    amount = payload.get("amount_paise")
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        raise ValidationError("Credit note amount must be a positive integer in paise")
    tax = payload.get("tax_paise")
    if tax is None:
        taxable_base = order.subtotal_paise + order.tax_paise
        tax = int(round(amount * order.tax_paise / taxable_base)) if taxable_base else 0
    if not reason or len(reason) > 500:
        raise ValidationError("Credit note reason is required and must be at most 500 characters")
    if not isinstance(tax, int) or isinstance(tax, bool) or tax < 0 or tax > amount:
        raise ValidationError("Credit note GST amount must be between zero and the credit amount")
    issued = db.query(CreditNote).filter(
        CreditNote.seller_id == seller.id, CreditNote.order_id == order.id,
        CreditNote.status == "issued",
    ).all()
    already_credited = sum(row.amount_paise for row in issued)
    if already_credited + amount > order.total_paise:
        raise ValidationError("Credit notes cannot exceed the original invoice total")
    number = f"CN-{order.number}-{len(issued) + 1:03d}"
    note = CreditNote(
        number=number, seller_id=seller.id, order_id=order.id,
        created_by_user_id=user.id, reason=reason,
        amount_paise=amount, tax_paise=tax, status="issued",
    )
    db.add(note)
    db.add(OrderEvent(
        order_id=order.id, event_type="invoice.credit_note_issued", actor_role="seller",
        note=f"Credit note {number} issued against invoice {order.number}.",
        meta={"credit_note_number": number, "amount_paise": amount, "tax_paise": tax},
    ))
    audit.record(db, user, "order.credit_note_issued", "order", order.id,
                 {"credit_note_number": number, "amount_paise": amount, "tax_paise": tax})
    db.commit()
    db.refresh(note)
    return {
        "id": note.id, "number": note.number, "order_id": note.order_id,
        "reason": note.reason, "amount_paise": note.amount_paise,
        "tax_paise": note.tax_paise, "status": note.status, "created_at": note.created_at,
        "invoice_url": f"/api/v1/seller/credit-notes/{note.id}/invoice",
    }


@router.get("/orders/{order_id}/credit-notes")
def list_credit_notes(
    order_id: str,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    order = _owned_order(db, seller.id, order_id)
    rows = db.query(CreditNote).filter(
        CreditNote.seller_id == seller.id, CreditNote.order_id == order.id
    ).order_by(CreditNote.created_at.desc()).all()
    return [{
        "id": row.id, "number": row.number, "reason": row.reason,
        "amount_paise": row.amount_paise, "tax_paise": row.tax_paise,
        "status": row.status, "created_at": row.created_at,
        "invoice_url": f"/api/v1/seller/credit-notes/{row.id}/invoice",
    } for row in rows]


@router.get("/credit-notes/{credit_note_id}/invoice", response_class=Response)
def credit_note_document(
    credit_note_id: str,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    note = db.query(CreditNote).filter(
        CreditNote.id == credit_note_id, CreditNote.seller_id == seller.id
    ).first()
    if not note:
        raise NotFound("Credit note not found")
    order = _owned_order(db, seller.id, note.order_id)
    seller_name = html.escape(seller.business_name)
    content = f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Credit Note {html.escape(note.number)}</title>
    <style>body{{font:14px Arial,sans-serif;max-width:760px;margin:40px auto;color:#222}}.muted{{color:#666}}</style>
    <h1>Credit Note</h1><h2>{html.escape(note.number)}</h2>
    <p>Supplier: {seller_name} · GSTIN: {html.escape(seller.gstin or 'Not provided')}</p>
    <p>Original invoice: {html.escape(order.number)} · Date: {order.placed_at.strftime('%d %b %Y')}</p>
    <p>Customer: {html.escape(order.customer_name)} · Place of supply: {html.escape(order.shipping_state)}</p>
    <p>Reason: {html.escape(note.reason)}</p>
    <h2>Credit amount: ₹{note.amount_paise / 100:,.2f}</h2>
    <p>Included GST credit: ₹{note.tax_paise / 100:,.2f}</p>
    <p class="muted">This seller-issued credit note references the original invoice. The seller remains responsible for statutory GST reporting and any required portal filing.</p>
    </html>"""
    return Response(content=content, media_type="text/html",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/orders/{order_id}/delhivery/book")
def book_delhivery_shipment(
    order_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
    pickup_location: str = "Primary",
):
    order = db.query(Order).filter(
        Order.id == order_id, Order.seller_id == seller.id
    ).with_for_update().first()
    if not order:
        raise NotFound("Order not found")
    if order.status in ("cancelled", "returned", "delivered"):
        raise ValidationError("This order cannot be booked for shipment")
    if order.payment_method != "cod" and order.payment_status != "paid":
        raise ValidationError("Confirm prepaid payment before booking the shipment")
    if order.tracking_number:
        if order.courier != "Delhivery":
            raise ValidationError("A shipment is already booked with another courier")
        return {"waybill": order.tracking_number, "tracking_url": order.tracking_url}
    from app.services import delhivery

    rows = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
    order_data = {
        "number": order.number, "customer_name": order.customer_name,
        "address": order.shipping_address, "city": order.shipping_city,
        "state": order.shipping_state, "pincode": order.shipping_pincode,
        "phone": order.customer_phone, "payment_method": order.payment_method,
        "total_rupees": round(order.total_paise / 100, 2),
        "weight_kg": 0.5,
    }
    item_data = [{"name": row.product_name, "units": row.quantity} for row in rows]
    created = delhivery.create_shipment(order_data, item_data, pickup_location)
    order.provider_shipment_id = str(created["shipment_id"])
    order.tracking_number = str(created["waybill"])
    order.courier = "Delhivery"
    order.tracking_url = str(created["tracking_url"])[:400]
    order.status = "shipped"
    order.shipped_at = datetime.now(timezone.utc)
    db.add(OrderEvent(
        order_id=order.id, event_type="order.shipped", actor_role="seller",
        note="Delhivery returned a waybill and accepted the shipment booking.",
        meta={"provider": "delhivery", "waybill": order.tracking_number},
    ))
    record_order_status(
        db, order, "shipment.shipped", "verified",
        "Delhivery returned an authenticated booking response.",
        {"provider": "delhivery", "waybill": order.tracking_number}, user.id,
    )
    audit.record(db, user, "order.delhivery_booked", "order", order.id, {"waybill": order.tracking_number})
    db.commit()
    return {"waybill": order.tracking_number, "tracking_url": order.tracking_url}


@router.post("/orders/{order_id}/delhivery/return")
def create_delhivery_return(
    order_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    reason: str = Query(min_length=3, max_length=250),
    pickup_location: str = Query(default="Primary", min_length=2, max_length=100),
    db: Session = Depends(get_db),
):
    """Create one full-order Delhivery reverse pickup from the customer's address."""
    order = db.query(Order).filter(
        Order.id == order_id, Order.seller_id == seller.id
    ).with_for_update().first()
    if not order:
        raise NotFound("Order not found")
    if order.courier != "Delhivery" or not order.tracking_number:
        raise ValidationError("A delivered Delhivery shipment is required for a return")
    if order.status != "delivered":
        raise ValidationError("Only delivered orders can be returned")
    if order.provider_return_id:
        return {"return_waybill": order.provider_return_id, "status": "already_created"}
    if not all((seller.address, seller.city, seller.state, seller.pincode, seller.phone)):
        raise ValidationError("Complete seller return address, city, state, pincode and phone are required")
    from app.services import delhivery

    rows = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
    order_data = {
        "number": order.number, "customer_name": order.customer_name,
        "address": order.shipping_address, "city": order.shipping_city,
        "state": order.shipping_state, "pincode": order.shipping_pincode,
        "phone": order.customer_phone, "total_rupees": round(order.total_paise / 100, 2),
        "weight_kg": 0.5,
    }
    item_data = [{"name": row.product_name, "units": row.quantity} for row in rows]
    created = delhivery.create_return_shipment(
        order_data, item_data, pickup_location,
        {
            "name": seller.business_name, "address": seller.address,
            "city": seller.city, "state": seller.state, "pincode": seller.pincode,
            "phone": seller.phone,
        },
        reason,
    )
    order.provider_return_id = str(created["return_id"])
    db.add(OrderEvent(
        order_id=order.id, event_type="shipment.return_pickup_created", actor_role="seller",
        note="Delhivery accepted a reverse pickup request.",
        meta={"provider": "delhivery", "return_waybill": created["waybill"], "reason": reason[:250]},
    ))
    audit.record(db, user, "order.delhivery_return_created", "order", order.id,
                 {"return_waybill": created["waybill"]})
    db.commit()
    return {"return_waybill": created["waybill"], "tracking_url": created["tracking_url"], "status": "created"}


@router.get("/orders/{order_id}/delhivery/label")
def get_delhivery_label(
    order_id: str,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    order = _owned_order(db, seller.id, order_id)
    if order.courier != "Delhivery" or not order.tracking_number:
        raise ValidationError("This order has no Delhivery waybill")
    from app.services import delhivery

    label = delhivery.get_shipping_label(order.tracking_number)
    if label.get("pdf_bytes"):
        return Response(
            content=label["pdf_bytes"], media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="mworigin-{order.number}-label.pdf"',
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
    parsed = urlparse(label["label_url"])
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (host.endswith(".delhivery.com") or host.endswith(".amazonaws.com")):
        raise ServiceUnavailable("Delhivery returned a label URL outside the allowed provider domains")
    return RedirectResponse(label["label_url"], status_code=302)


@router.post("/orders/{order_id}/delhivery/refresh-tracking")
def refresh_delhivery_tracking(
    order_id: str,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(
        Order.id == order_id, Order.seller_id == seller.id
    ).with_for_update().first()
    if not order:
        raise NotFound("Order not found")
    if order.courier != "Delhivery" or not order.tracking_number:
        raise ValidationError("This order has no Delhivery waybill")
    from app.services import delhivery

    result = delhivery.track_shipment(order.tracking_number)
    status_text = result["status"].lower()
    mapped = "delivered" if "deliver" in status_text else (
        "shipped" if any(word in status_text for word in ("transit", "dispatch", "pickup", "manifest")) else ""
    )
    if mapped and order.status != mapped and order.status not in ("cancelled", "returned"):
        order.status = mapped
        if mapped == "delivered":
            order.delivered_at = datetime.now(timezone.utc)
        db.add(OrderEvent(
            order_id=order.id, event_type=f"shipment.{mapped}", actor_role="system",
            note=f"Delhivery tracking update: {result['status'][:180]}",
            meta={"provider": "delhivery", "waybill": order.tracking_number},
        ))
        db.commit()
    return {"waybill": order.tracking_number, "provider_status": result["status"], "order_status": order.status}


@router.post("/orders/{order_id}/whatsapp/send-template")
def send_order_whatsapp_template(
    order_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    template_name: str = Query(default="mworigin_order_update", min_length=2, max_length=128),
    language: str = Query(default="en", min_length=2, max_length=10),
    opt_in_confirmed: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    order = _owned_order(db, seller.id, order_id)
    if not opt_in_confirmed:
        raise ValidationError("Confirm that the customer opted in to receive WhatsApp messages before sending")
    if not order.customer_phone:
        raise ValidationError("Customer phone number is missing")
    from app.services.whatsapp_cloud import send_template

    result = send_template(
        db,
        seller.id,
        order.customer_phone,
        template_name,
        language,
        [order.number, order.status.replace("_", " "), order.tracking_number or "Not available"],
    )
    from app.models import ProviderWebhookEvent

    db.add(
        ProviderWebhookEvent(
            provider="whatsapp",
            provider_event_id=result["message_id"],
            event_type="message.sent",
            payload={"message_id": result["message_id"], "template": template_name},
            status="processed",
            order_id=order.id,
            processed_at=datetime.now(timezone.utc),
        )
    )
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="whatsapp.template_sent",
            actor_role="seller",
            note="WhatsApp Cloud API accepted an approved template message.",
            meta={"message_id": result["message_id"], "template": template_name, "customer_opt_in_confirmed": True},
        )
    )
    audit.record(
        db, user, "order.whatsapp_template_sent", "order", order.id,
        {"message_id": result["message_id"], "template": template_name},
    )
    db.commit()
    return {"status": "accepted", **result}


@router.post("/orders/{order_id}/package-photos", response_model=OrderOut)
def upload_package_photo(
    order_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
    file: UploadFile = File(...),
):
    order = _owned_order(db, seller.id, order_id)
    photos = list(order.package_photos or [])
    if len(photos) >= 8:
        raise ValidationError("You can add up to 8 package photos per order")
    path = save_image(file, "orders")
    photos.append(path)
    order.package_photos = photos
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="order.package_photo",
            actor_role="seller",
            note="Seller added a package-ready photo",
            meta={"path": path},
        )
    )
    audit.record(db, user, "order.package_photo_added", "order", order.id, {"path": path})
    db.commit()
    db.refresh(order)
    return order_out(db, order)


@router.delete("/orders/{order_id}/package-photos/{index}", response_model=OrderOut)
def delete_package_photo(
    order_id: str,
    index: int,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    order = _owned_order(db, seller.id, order_id)
    photos = list(order.package_photos or [])
    if index < 0 or index >= len(photos):
        raise NotFound("Package photo not found")
    path = photos.pop(index)
    order.package_photos = photos
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="order.package_photo_removed",
            actor_role="seller",
            note="Seller removed a package-ready photo",
            meta={"path": path},
        )
    )
    audit.record(db, user, "order.package_photo_removed", "order", order.id, {"path": path})
    db.commit()
    db.refresh(order)
    return order_out(db, order)


@router.get("/orders/{order_id}/invoice", response_class=Response)
def seller_invoice(order_id: str, seller: CurrentSeller, db: Session = Depends(get_db)):
    order = _owned_order(db, seller.id, order_id)
    return Response(content=invoice_html(db, order), media_type="text/html")


@router.patch("/orders/{order_id}", response_model=OrderOut)
def update_order(
    order_id: str,
    payload: OrderUpdateIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    order = _owned_order(db, seller.id, order_id)
    data = payload.model_dump(exclude_unset=True)
    previous_status = order.status
    new_status = data.get("status")
    payment_change = data.get("payment_status")
    if payment_change == "paid":
        raise ValidationError("Use the payment confirmation action after reconciling payment")
    if order.payment_status == "paid" and payment_change not in (None, "refunded"):
        raise ValidationError("A confirmed payment cannot be changed back to unpaid")
    if payment_change == "refunded" and order.payment_status != "paid":
        raise ValidationError("Only a confirmed payment can be marked refunded")

    if new_status and new_status != previous_status:
        now = utcnow()
        if new_status == "confirmed":
            order.confirmed_at = now
        elif new_status == "shipped":
            order.shipped_at = now
        elif new_status == "delivered":
            order.delivered_at = now
        elif new_status == "cancelled":
            order.cancelled_at = now
        elif new_status == "returned":
            order.cancelled_at = order.cancelled_at or now

        if new_status in ("cancelled", "returned") and previous_status not in ("cancelled", "returned"):
            items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
            for item in items:
                if not item.product_id:
                    continue
                product = db.get(Product, item.product_id)
                if not product or not product.track_inventory:
                    continue
                product.stock_quantity += item.quantity
                if product.stock_status == "out_of_stock" and product.stock_quantity > 0:
                    product.stock_status = "in_stock"
                db.add(
                    InventoryMovement(
                        seller_id=seller.id,
                        product_id=product.id,
                        order_id=order.id,
                        delta=item.quantity,
                        reason="return" if new_status == "returned" else "correction",
                        note=f"Order {order.number} {new_status}",
                    )
                )

    for field in ("status", "payment_status", "courier", "tracking_number", "tracking_url", "internal_notes"):
        if field in data and data[field] is not None:
            value = data[field]
            setattr(order, field, value.strip() if isinstance(value, str) else value)

    if new_status and new_status != previous_status:
        db.add(
            OrderEvent(
                order_id=order.id,
                event_type=f"order.{new_status}",
                actor_role="seller",
                note=f"Status changed from {previous_status} to {new_status}",
                meta={"from": previous_status, "to": new_status},
            )
        )
    elif data:
        db.add(
            OrderEvent(
                order_id=order.id,
                event_type="order.updated",
                actor_role="seller",
                note="Order details updated",
                meta={"fields": sorted(data)},
            )
        )

    if new_status and new_status != previous_status:
        trust_events = {
            "confirmed": ("fulfilment.confirmed", "verified", "Seller confirmed the order."),
            "packed": ("fulfilment.packed", "verified", "Order packed and ready for handover."),
            "shipped": ("shipment.dispatched", "verified", "Order handed to the courier."),
            "delivered": ("shipment.delivered", "verified", "Order delivered to the buyer."),
            "cancelled": ("fulfilment.cancelled", "failed", "Order cancelled by the seller."),
            "returned": ("fulfilment.returned", "verified", "Order returned and processed."),
        }
        event = trust_events.get(new_status)
        if event:
            record_order_status(
                db, order, event[0], event[1], event[2],
                {"courier": order.courier, "tracking_number": order.tracking_number},
                user.id,
            )
    if data.get("payment_status") == "refunded":
        record_order_status(
            db, order,
            "payment.refunded",
            "pending",
            "Payment refund was reported by the seller.",
            {
                "payment_status": data["payment_status"],
                "evidence_source": "seller_reported",
            },
            user.id,
        )

    audit.record(db, user, "order.updated", "order", order.id, {"fields": sorted(data)})
    event_payload = {
        "order_id": order.id,
        "number": order.number,
        "status": order.status,
        "payment_status": order.payment_status,
        "courier": order.courier,
        "tracking_number": order.tracking_number,
        "tracking_url": order.tracking_url,
    }
    webhooks.dispatch_event(db, seller.id, "order.status_changed", event_payload)
    app_service.dispatch_app_event(db, seller.id, "order.status_changed", event_payload)
    db.commit()
    db.refresh(order)
    return order_out(db, order)


@router.post("/orders/{order_id}/payment-confirm", response_model=OrderOut)
def confirm_order_payment(
    order_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    order = _owned_order(db, seller.id, order_id)
    if order.payment_status == "paid":
        raise ValidationError("Payment is already confirmed")
    if order.payment_method == "cod":
        if order.status != "delivered":
            raise ValidationError("Confirm COD payment after delivery")
    elif not order.payment_reference:
        raise ValidationError("A buyer payment reference is required before confirmation")

    order.payment_status = "paid"
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="payment.confirmed",
            actor_role="seller",
            note="Seller reconciled and confirmed payment.",
            meta={"payment_method": order.payment_method},
        )
    )
    record_order_status(
        db,
        order,
        "payment.seller_confirmed",
        "pending",
        "Seller reconciled and reported payment.",
        {
            "payment_method": order.payment_method,
            "evidence_source": "seller_reported",
            "independent_verification": False,
        },
        user.id,
    )
    audit.record(
        db,
        user,
        "order.payment_confirmed",
        "order",
        order.id,
        {"payment_method": order.payment_method},
    )
    event_payload = {
        "order_id": order.id,
        "number": order.number,
        "status": order.status,
        "payment_status": order.payment_status,
        "payment_method": order.payment_method,
    }
    webhooks.dispatch_event(db, seller.id, "order.paid", event_payload)
    app_service.dispatch_app_event(db, seller.id, "order.paid", event_payload)
    db.commit()
    db.refresh(order)
    return order_out(db, order)


@router.patch(
    "/orders/{order_id}/complaints/{complaint_id}",
    response_model=OrderOut,
)
def update_order_complaint(
    order_id: str,
    complaint_id: str,
    payload: OrderComplaintUpdateIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    order = _owned_order(db, seller.id, order_id)
    complaint = db.get(OrderComplaint, complaint_id)
    if not complaint or complaint.order_id != order.id:
        raise NotFound("Complaint not found")
    complaint.status = payload.status
    complaint.resolution_note = payload.resolution_note.strip()
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type=f"complaint.{payload.status}",
            actor_role="seller",
            note="Seller updated the customer complaint.",
            meta={"complaint_id": complaint.id, "status": complaint.status},
        )
    )
    audit.record(
        db,
        user,
        "order.complaint_updated",
        "order_complaint",
        complaint.id,
        {"status": complaint.status},
    )
    db.commit()
    db.refresh(order)
    return order_out(db, order)


@router.post("/orders/{order_id}/verify", response_model=OrderOut)
def verify_order(
    order_id: str,
    payload: OrderVerifyIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    order = _owned_order(db, seller.id, order_id)
    if not order.verification_code:
        raise ValidationError("This order does not need verification")
    if order.verification_status == "verified":
        raise ValidationError("This order is already verified")
    if payload.code.strip() != order.verification_code:
        raise ValidationError("Verification code does not match")
    order.verification_status = "verified"
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="order.verified",
            actor_role="seller",
            note="Seller verified the handover code.",
            meta={"verification_status": "verified"},
        )
    )
    record_order_status(
        db, order, "order.verified", "verified", "Buyer handover code verified.",
        {"verification_status": "verified"}, user.id,
    )
    audit.record(db, user, "order.verified", "order", order.id)
    db.commit()
    db.refresh(order)
    return order_out(db, order)


@router.get("/inventory", response_model=Page[InventoryRowOut])
def list_inventory(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, max_length=120),
    low_stock: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
):
    query = db.query(Product).filter(Product.seller_id == seller.id)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(Product.name.ilike(term), Product.sku.ilike(term)))
    if low_stock:
        query = query.filter(Product.track_inventory.is_(True), Product.stock_quantity <= 5)
    query = query.order_by(Product.updated_at.desc())
    rows, total = paginate(query, page, page_size)
    return Page[InventoryRowOut](
        items=[_inventory_row(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, math.ceil(total / page_size)),
    )


@router.patch("/inventory/{product_id}", response_model=InventoryRowOut)
def update_inventory(
    product_id: str,
    payload: InventoryUpdateIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    product = _owned_product(db, seller.id, product_id)
    data = payload.model_dump(exclude_unset=True)
    if "track_inventory" in data and data["track_inventory"] is not None:
        product.track_inventory = data["track_inventory"]
    if "stock_quantity" in data and data["stock_quantity"] is not None:
        delta = data["stock_quantity"] - product.stock_quantity
        product.stock_quantity = data["stock_quantity"]
        if delta:
            db.add(
                InventoryMovement(
                    seller_id=seller.id,
                    product_id=product.id,
                    delta=delta,
                    reason="adjustment",
                    note="Stock set from inventory page",
                )
            )
    if "stock_status" in data and data["stock_status"] is not None:
        product.stock_status = data["stock_status"]
    if product.track_inventory:
        if product.stock_quantity <= 0:
            product.stock_status = "out_of_stock"
        elif product.stock_status == "out_of_stock":
            product.stock_status = "in_stock"
    audit.record(db, user, "inventory.updated", "product", product.id, {"fields": sorted(data)})
    db.commit()
    db.refresh(product)
    return _inventory_row(product)


@router.post("/inventory/{product_id}/adjust", response_model=InventoryRowOut)
def adjust_inventory(
    product_id: str,
    payload: InventoryAdjustIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    product = _owned_product(db, seller.id, product_id)
    new_quantity = product.stock_quantity + payload.delta
    if new_quantity < 0:
        raise ValidationError("Stock cannot go below zero")
    product.track_inventory = True
    product.stock_quantity = new_quantity
    product.stock_status = "out_of_stock" if new_quantity == 0 else "in_stock"
    db.add(
        InventoryMovement(
            seller_id=seller.id,
            product_id=product.id,
            delta=payload.delta,
            reason=payload.reason,
            note=payload.note.strip(),
        )
    )
    audit.record(db, user, "inventory.adjusted", "product", product.id, {"delta": payload.delta})
    db.commit()
    db.refresh(product)
    return _inventory_row(product)


@router.get("/inventory/{product_id}/movements", response_model=list[InventoryMovementOut])
def inventory_movements(
    product_id: str,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
):
    _owned_product(db, seller.id, product_id)
    return (
        db.query(InventoryMovement)
        .filter(InventoryMovement.product_id == product_id)
        .order_by(InventoryMovement.created_at.desc())
        .limit(limit)
        .all()
    )
