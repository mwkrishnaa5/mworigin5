from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import CurrentSeller, CurrentUser
from app.core.errors import NotFound, ValidationError
from app.core.utils import utcnow
from app.models import (
    ChannelConversation,
    ChannelMessage,
    CrmCustomer,
    CrmFollowUp,
    Enquiry,
    IntegrationConnection,
    IntegrationLead,
    InstagramConnection,
    Order,
    ProviderWebhookEvent,
    Product,
    Quotation,
    WhatsAppConnection,
)
from app.schemas.models import (
    CrmCustomerDetailOut,
    CrmCustomerOut,
    CrmFollowUpIn,
    CrmFollowUpOut,
)
from app.services import audit
from app.services.whatsapp_cloud import send_text

router = APIRouter(prefix="/seller/crm", tags=["seller CRM"])


@router.get("/conversations")
def list_channel_conversations(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
    status: str = Query(default="open", max_length=20),
):
    query = db.query(ChannelConversation).filter(
        ChannelConversation.seller_id == seller.id,
        ChannelConversation.provider == "whatsapp",
    )
    if status != "all":
        query = query.filter(ChannelConversation.status == status)
    rows = query.order_by(ChannelConversation.last_message_at.desc()).limit(200).all()
    result = []
    for row in rows:
        messages = db.query(ChannelMessage).filter(
            ChannelMessage.conversation_id == row.id
        ).order_by(ChannelMessage.created_at.desc()).limit(50).all()
        result.append({
            "id": row.id, "customer_id": row.customer_id,
            "participant_external_id": row.participant_external_id,
            "participant_name": row.participant_name,
            "status": row.status, "unread_count": row.unread_count,
            "assigned_user_id": row.assigned_user_id,
            "last_message_at": row.last_message_at,
            "messages": [{
                "id": message.id, "provider_message_id": message.provider_message_id,
                "direction": message.direction, "body": message.body,
                "status": message.status, "created_at": message.created_at,
            } for message in reversed(messages)],
        })
    return {"items": result}


@router.post("/conversations/{conversation_id}/assign")
def assign_channel_conversation(
    conversation_id: str,
    payload: dict,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    conversation = db.query(ChannelConversation).filter(
        ChannelConversation.id == conversation_id,
        ChannelConversation.seller_id == seller.id,
        ChannelConversation.provider == "whatsapp",
    ).first()
    if not conversation:
        raise NotFound("WhatsApp conversation not found")
    assignee = payload.get("assigned_user_id")
    if assignee not in (None, "", user.id):
        raise ValidationError("Only the authenticated seller account can be assigned until seller staff roles are enabled")
    conversation.assigned_user_id = user.id if assignee in (None, "") else assignee
    db.commit()
    return {"id": conversation.id, "assigned_user_id": conversation.assigned_user_id}


@router.post("/conversations/{conversation_id}/reply")
def reply_to_channel_conversation(
    conversation_id: str,
    payload: dict,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    conversation = db.query(ChannelConversation).filter(
        ChannelConversation.id == conversation_id,
        ChannelConversation.seller_id == seller.id,
        ChannelConversation.provider == "whatsapp",
    ).with_for_update().first()
    if not conversation:
        raise NotFound("WhatsApp conversation not found")
    body = str(payload.get("message", "")).strip()
    if not body or len(body) > 4096:
        raise ValidationError("Reply must contain 1–4096 characters")
    result = send_text(db, seller.id, conversation.participant_external_id, body)
    connection = db.query(WhatsAppConnection).filter(
        WhatsAppConnection.seller_id == seller.id,
        WhatsAppConnection.mode == "cloud_api",
        WhatsAppConnection.status.in_(("configured", "verified")),
    ).first()
    message = ChannelMessage(
        conversation_id=conversation.id,
        provider_message_id=result["message_id"],
        direction="outbound",
        sender_external_id=connection.provider_phone_number_id if connection else "",
        recipient_external_id=conversation.participant_external_id,
        body=body,
        media=[],
        status="sent",
        raw_event={"source": "seller_crm"},
    )
    db.add(message)
    conversation.assigned_user_id = user.id
    conversation.last_message_at = utcnow()
    conversation.status = "open"
    db.commit()
    return {"id": message.id, "provider_message_id": message.provider_message_id, "status": message.status}


@router.post("/conversations/{conversation_id}/read")
def mark_channel_conversation_read(
    conversation_id: str,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    conversation = db.query(ChannelConversation).filter(
        ChannelConversation.id == conversation_id,
        ChannelConversation.seller_id == seller.id,
        ChannelConversation.provider == "whatsapp",
    ).first()
    if not conversation:
        raise NotFound("WhatsApp conversation not found")
    conversation.unread_count = 0
    db.commit()
    return {"id": conversation.id, "unread_count": 0}


@router.get("/channels")
def channel_capabilities(seller: CurrentSeller, db: Session = Depends(get_db)):
    whatsapp = db.query(WhatsAppConnection).filter(WhatsAppConnection.seller_id == seller.id).first()
    instagram = db.query(InstagramConnection).filter(InstagramConnection.seller_id == seller.id).first()
    integrations = db.query(IntegrationConnection).filter(IntegrationConnection.seller_id == seller.id).all()
    return {
        "marketplace": {"enabled": True, "operations": ["enquiry", "customer_order_history"]},
        "seller_website": {"enabled": True, "operations": ["checkout", "order", "tracking"]},
        "whatsapp": {
            "enabled": bool(whatsapp and whatsapp.status == "connected"),
            "mode": whatsapp.mode if whatsapp else "not_configured",
            "operations": ["click_to_chat"] if not whatsapp or whatsapp.mode == "click_to_chat" else ["connection_ready"],
        },
        "instagram": {
            "enabled": bool(instagram and instagram.status == "connected"),
            "operations": ["send", "receive"] if instagram and instagram.status == "connected" else [],
            "reason": "" if instagram and instagram.status == "connected" else "Instagram messaging credentials or webhook subscription not configured",
        },
        "facebook": {"enabled": False, "operations": [], "reason": "Provider messaging API not configured"},
        "integrations": [
            {"provider": row.provider, "status": row.status, "sync_status": row.sync_status}
            for row in integrations
        ],
    }


@router.post("/ai/query")
def ai_business_query(
    payload: dict,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    question = str(payload.get("question", "")).strip()
    if len(question) < 3:
        raise ValidationError("Enter a business question")

    lowered = question.lower()
    sources: list[dict] = []
    answer_parts: list[str] = []

    if any(word in lowered for word in ("product", "inventory", "stock", "price", "catalog")):
        products = db.query(Product).filter(Product.seller_id == seller.id).order_by(Product.updated_at.desc()).limit(20).all()
        active = [row for row in products if row.status == "active"]
        low_stock = [row for row in active if row.track_inventory and row.stock_quantity <= 5]
        answer_parts.append(
            f"{len(active)} active products found. "
            f"{len(low_stock)} tracked products currently have 5 or fewer units."
        )
        sources.append({"type": "product_catalog", "count": len(products)})

    if any(word in lowered for word in ("lead", "enquiry", "customer", "conversation", "quote")):
        enquiries = db.query(Enquiry).filter(Enquiry.seller_id == seller.id).all()
        open_enquiries = [row for row in enquiries if row.status not in ("closed", "cancelled", "spam")]
        answer_parts.append(
            f"{len(enquiries)} enquiries exist; {len(open_enquiries)} are not closed, cancelled or spam."
        )
        sources.append({"type": "enquiries", "count": len(enquiries)})

    if any(word in lowered for word in ("order", "sales", "revenue", "shipping", "fulfil")):
        orders = db.query(Order).filter(Order.seller_id == seller.id).all()
        active_orders = [row for row in orders if row.status not in ("cancelled", "returned")]
        revenue = sum(row.total_paise for row in active_orders)
        answer_parts.append(
            f"{len(orders)} total orders. {len(active_orders)} are not cancelled or returned."
            f" Recorded order value is ₹{revenue / 100:,.2f}; this is not an accounting revenue confirmation."
        )
        sources.append({"type": "orders", "count": len(orders)})

    if not answer_parts:
        answer_parts.append(
            "I could not identify a supported business data area in that question. "
            "Try product, stock, customer, enquiry, quotation or order."
        )

    audit.record(
        db,
        user,
        "ai.business_query",
        "seller",
        seller.id,
        {"question": question, "source_types": [source["type"] for source in sources]},
    )
    db.commit()
    return {
        "answer": " ".join(answer_parts),
        "sources": sources,
        "actions_performed": [],
        "human_approval_required": True,
    }


def _owned_customer(db: Session, seller_id: str, customer_id: str) -> CrmCustomer:
    customer = db.get(CrmCustomer, customer_id)
    if not customer or customer.seller_id != seller_id or customer.merged_into_id:
        raise NotFound("Customer not found")
    return customer


def _find_customer(db: Session, seller_id: str, *, customer_user_id: str | None = None, email: str = "", phone: str = "") -> CrmCustomer | None:
    query = db.query(CrmCustomer).filter(CrmCustomer.seller_id == seller_id, CrmCustomer.merged_into_id.is_(None))
    if customer_user_id:
        found = query.filter(CrmCustomer.customer_user_id == customer_user_id).first()
        if found:
            return found
    if email:
        found = query.filter(CrmCustomer.email == email.strip().lower()).first()
        if found:
            return found
    if phone:
        found = query.filter(CrmCustomer.phone == phone.strip()).first()
        if found:
            return found
    return None


def _sync_customer(db: Session, seller_id: str, *, customer_user_id: str | None = None, name: str = "", email: str = "", phone: str = "", company: str = "", channel: str = "marketplace", source_lead_id: str | None = None) -> CrmCustomer:
    normalized_email = email.strip().lower()
    normalized_phone = phone.strip()
    customer = _find_customer(
        db,
        seller_id,
        customer_user_id=customer_user_id,
        email=normalized_email,
        phone=normalized_phone,
    )
    if customer:
        if customer_user_id and not customer.customer_user_id:
            customer.customer_user_id = customer_user_id
        if name and not customer.name:
            customer.name = name
        if normalized_email and not customer.email:
            customer.email = normalized_email
        if normalized_phone and not customer.phone:
            customer.phone = normalized_phone
        if company and not customer.company:
            customer.company = company
        if source_lead_id and not customer.source_lead_id:
            customer.source_lead_id = source_lead_id
        db.commit()
        db.refresh(customer)
        return customer
    customer = CrmCustomer(
        seller_id=seller_id,
        customer_user_id=customer_user_id,
        name=name.strip(),
        email=normalized_email,
        phone=normalized_phone,
        company=company.strip(),
        channel=channel,
        source_lead_id=source_lead_id,
        lead_status="new",
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


def _sync_existing_customers(db: Session, seller_id: str) -> None:
    enquiries = db.query(Enquiry).filter(Enquiry.seller_id == seller_id).all()
    for enquiry in enquiries:
        _sync_customer(
            db,
            seller_id,
            customer_user_id=enquiry.customer_id,
            name=enquiry.contact_name,
            email=enquiry.contact_email,
            phone=enquiry.contact_phone,
            company=enquiry.company_name,
            channel=enquiry.source or "marketplace",
        )

    orders = db.query(Order).filter(Order.seller_id == seller_id).all()
    for order in orders:
        channel = order.source or "website"
        _sync_customer(
            db,
            seller_id,
            customer_user_id=order.customer_user_id,
            name=order.customer_name,
            email=order.customer_email,
            phone=order.customer_phone,
            channel=channel,
        )

    leads = db.query(IntegrationLead).filter(IntegrationLead.seller_id == seller_id).all()
    for lead in leads:
        _sync_customer(
            db,
            seller_id,
            name=lead.name,
            email=lead.email,
            phone=lead.phone,
            company=lead.company,
            channel="integration",
            source_lead_id=lead.id,
        )


@router.get("/customers", response_model=list[CrmCustomerOut])
def list_customers(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
    status: str | None = Query(default=None, max_length=30),
    q: str | None = Query(default=None, max_length=120),
):
    _sync_existing_customers(db, seller.id)
    query = db.query(CrmCustomer).filter(CrmCustomer.seller_id == seller.id, CrmCustomer.merged_into_id.is_(None))
    if status:
        query = query.filter(CrmCustomer.lead_status == status)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(CrmCustomer.name.ilike(term), CrmCustomer.email.ilike(term), CrmCustomer.phone.ilike(term), CrmCustomer.company.ilike(term)))
    return [CrmCustomerOut.model_validate(row) for row in query.order_by(CrmCustomer.updated_at.desc()).all()]


@router.patch("/customers/{customer_id}")
def update_customer(
    customer_id: str,
    payload: dict,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    customer = _owned_customer(db, seller.id, customer_id)
    status = payload.get("lead_status")
    allowed = {"new", "contacted", "qualified", "interested", "converted", "lost", "spam"}
    if status is not None:
        if status not in allowed:
            raise ValidationError(f"lead_status must be one of {sorted(allowed)}")
        customer.lead_status = status
    name = payload.get("name")
    company = payload.get("company")
    if isinstance(name, str):
        customer.name = name.strip()
    if isinstance(company, str):
        customer.company = company.strip()
    db.commit()
    db.refresh(customer)
    audit.record(db, user, "crm.customer.updated", "crm_customer", customer.id, {"lead_status": customer.lead_status})
    db.commit()
    return CrmCustomerOut.model_validate(customer)


@router.get("/customers/{customer_id}", response_model=CrmCustomerDetailOut)
def customer_detail(customer_id: str, seller: CurrentSeller, db: Session = Depends(get_db)):
    customer = _owned_customer(db, seller.id, customer_id)
    enquiry_query = db.query(Enquiry).filter(
        Enquiry.seller_id == seller.id,
        or_(
            Enquiry.customer_id == customer.customer_user_id if customer.customer_user_id else False,
            Enquiry.contact_email == customer.email if customer.email else False,
            Enquiry.contact_phone == customer.phone if customer.phone else False,
        ),
    )
    enquiries = enquiry_query.order_by(Enquiry.created_at.desc()).all()

    order_query = db.query(Order).filter(
        Order.seller_id == seller.id,
        or_(
            Order.customer_user_id == customer.customer_user_id if customer.customer_user_id else False,
            Order.customer_email == customer.email if customer.email else False,
            Order.customer_phone == customer.phone if customer.phone else False,
        ),
    )
    orders = order_query.order_by(Order.placed_at.desc()).all()

    enquiry_ids = [row.id for row in enquiries]
    quotation_count = db.query(Quotation).filter(Quotation.enquiry_id.in_(enquiry_ids)).count() if enquiry_ids else 0
    follow_up_count = db.query(CrmFollowUp).filter(CrmFollowUp.seller_id == seller.id, CrmFollowUp.customer_id == customer.id).count()

    data = CrmCustomerDetailOut.model_validate(customer)
    data.enquiry_count = len(enquiries)
    data.quotation_count = quotation_count
    data.order_count = len(orders)
    data.follow_up_count = follow_up_count
    return data


@router.get("/customers/{customer_id}/timeline")
def customer_timeline(
    customer_id: str,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=250),
):
    """Unified, seller-tenant-scoped customer history across enquiries, quotes, orders and follow-ups."""
    customer = _owned_customer(db, seller.id, customer_id)
    identity_filters = [
        Enquiry.contact_email == customer.email if customer.email else False,
        Enquiry.contact_phone == customer.phone if customer.phone else False,
    ]
    order_filters = [
        Order.customer_email == customer.email if customer.email else False,
        Order.customer_phone == customer.phone if customer.phone else False,
    ]
    if customer.customer_user_id:
        identity_filters.append(Enquiry.customer_id == customer.customer_user_id)
        order_filters.append(Order.customer_user_id == customer.customer_user_id)

    enquiries = (
        db.query(Enquiry)
        .filter(Enquiry.seller_id == seller.id, or_(*identity_filters))
        .order_by(Enquiry.created_at.desc())
        .limit(limit)
        .all()
    )
    orders = (
        db.query(Order)
        .filter(Order.seller_id == seller.id, or_(*order_filters))
        .order_by(Order.placed_at.desc())
        .limit(limit)
        .all()
    )
    enquiry_ids = [row.id for row in enquiries]
    quotations = (
        db.query(Quotation)
        .filter(Quotation.seller_id == seller.id, Quotation.enquiry_id.in_(enquiry_ids))
        .order_by(Quotation.created_at.desc())
        .limit(limit)
        .all()
    ) if enquiry_ids else []
    followups = (
        db.query(CrmFollowUp)
        .filter(CrmFollowUp.seller_id == seller.id, CrmFollowUp.customer_id == customer.id)
        .order_by(CrmFollowUp.created_at.desc())
        .limit(limit)
        .all()
    )
    events = []
    for row in enquiries:
        events.append({
            "type": "enquiry",
            "id": row.id,
            "occurred_at": row.created_at,
            "title": f"Enquiry {row.number}",
            "status": row.status,
            "summary": row.contact_name or row.company_name or "Customer enquiry",
            "amount_paise": row.estimated_total_paise,
            "href": f"/seller/enquiries/{row.id}",
        })
    for row in quotations:
        events.append({
            "type": "quotation",
            "id": row.id,
            "occurred_at": row.created_at,
            "title": "Quotation sent",
            "status": row.status,
            "summary": row.message,
            "amount_paise": row.total_paise,
            "href": f"/seller/enquiries/{row.enquiry_id}",
        })
    for row in orders:
        events.append({
            "type": "order",
            "id": row.id,
            "occurred_at": row.placed_at,
            "title": f"Order {row.number}",
            "status": row.status,
            "summary": f"Payment: {row.payment_status}",
            "amount_paise": row.total_paise,
            "href": f"/seller/orders/{row.id}",
        })
    order_ids = [row.id for row in orders]
    whatsapp_events = (
        db.query(ProviderWebhookEvent)
        .filter(
            ProviderWebhookEvent.provider == "whatsapp",
            ProviderWebhookEvent.order_id.in_(order_ids),
        )
        .order_by(ProviderWebhookEvent.received_at.desc())
        .limit(limit)
        .all()
    ) if order_ids else []
    for row in whatsapp_events:
        payload = row.payload or {}
        message_id = str(payload.get("message_id", ""))
        events.append({
            "type": "whatsapp",
            "id": row.id,
            "occurred_at": row.processed_at or row.received_at,
            "title": row.event_type.replace(".", " ").replace("_", " ").title(),
            "status": row.status,
            "summary": f"WhatsApp message {message_id[:24]}" if message_id else "WhatsApp message activity",
            "amount_paise": None,
            "href": f"/seller/orders/{row.order_id}" if row.order_id else "",
        })
    for row in followups:
        events.append({
            "type": "follow_up",
            "id": row.id,
            "occurred_at": row.created_at,
            "title": row.title,
            "status": row.status,
            "summary": row.note,
            "amount_paise": None,
            "due_at": row.due_at,
            "href": "",
        })
    events.sort(key=lambda item: item["occurred_at"], reverse=True)
    truncated = (
        len(events) > limit
        or len(enquiries) == limit
        or len(orders) == limit
        or len(quotations) == limit
        or len(followups) == limit
        or len(whatsapp_events) == limit
    )
    return {
        "customer_id": customer.id,
        "items": events[:limit],
        "total": len(events),
        "truncated": truncated,
    }


@router.get("/follow-ups", response_model=list[CrmFollowUpOut])
def list_followups(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
    status: str | None = Query(default=None, max_length=20),
):
    query = db.query(CrmFollowUp).filter(CrmFollowUp.seller_id == seller.id)
    if status:
        query = query.filter(CrmFollowUp.status == status)
    rows = query.order_by(CrmFollowUp.due_at.asc()).all()
    return [CrmFollowUpOut.model_validate(row) for row in rows]


@router.post("/follow-ups", response_model=CrmFollowUpOut, status_code=201)
def create_followup(
    payload: CrmFollowUpIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    customer = _owned_customer(db, seller.id, payload.customer_id)
    if payload.enquiry_id:
        enquiry = db.get(Enquiry, payload.enquiry_id)
        if not enquiry or enquiry.seller_id != seller.id:
            raise NotFound("Enquiry not found")
    if payload.order_id:
        order = db.get(Order, payload.order_id)
        if not order or order.seller_id != seller.id:
            raise NotFound("Order not found")
    if payload.due_at <= utcnow():
        raise ValidationError("Follow-up due_at must be in the future")
    row = CrmFollowUp(
        seller_id=seller.id,
        customer_id=customer.id,
        enquiry_id=payload.enquiry_id,
        order_id=payload.order_id,
        title=payload.title.strip(),
        note=payload.note.strip(),
        due_at=payload.due_at,
        status="pending",
        assigned_user_id=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit.record(db, user, "crm.follow_up.created", "crm_follow_up", row.id, {"customer_id": customer.id})
    db.commit()
    return CrmFollowUpOut.model_validate(row)


@router.post("/follow-ups/{follow_up_id}/complete", response_model=CrmFollowUpOut)
def complete_followup(
    follow_up_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    row = db.get(CrmFollowUp, follow_up_id)
    if not row or row.seller_id != seller.id:
        raise NotFound("Follow-up not found")
    row.status = "completed"
    row.completed_at = utcnow()
    db.commit()
    db.refresh(row)
    audit.record(db, user, "crm.follow_up.completed", "crm_follow_up", row.id)
    db.commit()
    return CrmFollowUpOut.model_validate(row)
