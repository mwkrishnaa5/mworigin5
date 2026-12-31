import math
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import CurrentUser, OptionalUser
from app.core.errors import Forbidden, NotFound, ValidationError
from app.core.utils import paginate
from app.models import Order, OrderComplaint, OrderEvent, Product, ProductImage, SellerWebsite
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
    if handoff:
        _handoff, _enquiry, raw_items = checkout_from_handoff(db, website, handoff)
        items = [HandoffItemOut(**row) for row in raw_items]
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


@router.get("/public/orders/{token}/invoice", response_class=Response)
def public_invoice(token: str, db: Session = Depends(get_db)):
    order = _order_by_public_token(db, token)
    if order.payment_status != "paid" and not (
        order.payment_method == "cod" and order.status == "delivered"
    ):
        raise ValidationError("The invoice is available after the seller confirms payment or COD delivery")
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
