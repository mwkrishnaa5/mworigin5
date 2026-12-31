import hashlib
import secrets
import base64
import io

import segno

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.config import settings
from app.core.deps import CurrentSeller, CurrentUser
from app.core.errors import Conflict, NotFound, ValidationError
from app.core.utils import new_id, utcnow
from app.models import Product, ProductVariant, ProductQrIdentity, ShopRack, ShopRackItem, ShopQrEvent
from app.services import audit


seller_router = APIRouter(prefix="/seller/qr-shop", tags=["smart qr shop"])
public_router = APIRouter(prefix="/public/qr", tags=["smart qr shop public"])


class RackCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: str = Field(default="", max_length=500)


class RackUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    status: str | None = Field(default=None, pattern="^(active|inactive)$")


class RackItemIn(BaseModel):
    product_id: str = Field(min_length=1, max_length=36)
    product_variant_id: str | None = Field(default=None, max_length=36)
    sort_order: int = Field(default=0, ge=0, le=10000)


class ProductQrIn(BaseModel):
    product_variant_id: str | None = Field(default=None, max_length=36)


def _token() -> str:
    return secrets.token_urlsafe(32)


def _token_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()



def _qr_data_uri(path: str) -> str:
    target = settings.public_base_url.rstrip("/") + path
    output = io.BytesIO()
    segno.make(target, error="M").save(output, kind="svg", scale=5, border=2)
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return "data:image/svg+xml;base64," + encoded

def _rack_owned(db: Session, seller_id: str, rack_id: str) -> ShopRack:
    rack = db.query(ShopRack).filter(ShopRack.id == rack_id, ShopRack.seller_id == seller_id).first()
    if not rack:
        raise NotFound("Rack not found")
    return rack


def _rack_out(rack: ShopRack, item_count: int = 0) -> dict:
    return {
        "id": rack.id,
        "name": rack.name,
        "description": rack.description,
        "status": rack.status,
        "item_count": item_count,
        "created_at": rack.created_at,
        "updated_at": rack.updated_at,
    }


@seller_router.get("/racks")
def list_racks(seller: CurrentSeller, db: Session = Depends(get_db)):
    racks = (
        db.query(ShopRack)
        .filter(ShopRack.seller_id == seller.id)
        .order_by(ShopRack.created_at.desc())
        .all()
    )
    result = []
    for rack in racks:
        count = (
            db.query(ShopRackItem)
            .filter(ShopRackItem.rack_id == rack.id, ShopRackItem.active.is_(True))
            .count()
        )
        result.append(_rack_out(rack, count))
    return result


@seller_router.post("/racks", status_code=201)
def create_rack(
    payload: RackCreateIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    raw_token = _token()
    rack = ShopRack(
        seller_id=seller.id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        public_token_hash=_token_hash(raw_token),
    )
    db.add(rack)
    db.flush()
    audit.record(db, user, "shop_rack.created", "shop_rack", rack.id, {"name": rack.name})
    db.commit()
    db.refresh(rack)
    result = _rack_out(rack)
    result["qr_path"] = f"/qr/racks/{raw_token}"
    result["qr_svg_data_uri"] = _qr_data_uri(result["qr_path"])
    return result


@seller_router.patch("/racks/{rack_id}")
def update_rack(
    rack_id: str,
    payload: RackUpdateIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    rack = _rack_owned(db, seller.id, rack_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        rack.name = data["name"].strip()
    if "description" in data and data["description"] is not None:
        rack.description = data["description"].strip()
    if "status" in data and data["status"] is not None:
        rack.status = data["status"]
    audit.record(db, user, "shop_rack.updated", "shop_rack", rack.id, data)
    db.commit()
    db.refresh(rack)
    count = db.query(ShopRackItem).filter(ShopRackItem.rack_id == rack.id, ShopRackItem.active.is_(True)).count()
    return _rack_out(rack, count)


@seller_router.post("/racks/{rack_id}/items", status_code=201)
def add_rack_item(
    rack_id: str,
    payload: RackItemIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    rack = _rack_owned(db, seller.id, rack_id)
    product = (
        db.query(Product)
        .filter(Product.id == payload.product_id, Product.seller_id == seller.id)
        .first()
    )
    if not product:
        raise NotFound("Product not found")
    if payload.product_variant_id:
        variant = (
            db.query(ProductVariant)
            .filter(
                ProductVariant.id == payload.product_variant_id,
                ProductVariant.product_id == product.id,
            )
            .first()
        )
        if not variant:
            raise ValidationError("Variant does not belong to this product")
    existing = (
        db.query(ShopRackItem)
        .filter(
            ShopRackItem.rack_id == rack.id,
            ShopRackItem.product_id == product.id,
            ShopRackItem.product_variant_id == payload.product_variant_id,
        )
        .first()
    )
    if existing:
        if existing.active:
            raise Conflict("This product or variant is already assigned to the rack")
        existing.active = True
        existing.sort_order = payload.sort_order
        item = existing
    else:
        item = ShopRackItem(
            rack_id=rack.id,
            product_id=product.id,
            product_variant_id=payload.product_variant_id,
            sort_order=payload.sort_order,
        )
        db.add(item)
    audit.record(db, user, "shop_rack.item_added", "shop_rack", rack.id, {
        "product_id": product.id,
        "product_variant_id": payload.product_variant_id,
    })
    db.commit()
    db.refresh(item)
    return {
        "id": item.id,
        "rack_id": item.rack_id,
        "product_id": item.product_id,
        "product_variant_id": item.product_variant_id,
        "sort_order": item.sort_order,
        "active": item.active,
    }


@seller_router.delete("/racks/{rack_id}/items/{item_id}", status_code=204)
def remove_rack_item(
    rack_id: str,
    item_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    rack = _rack_owned(db, seller.id, rack_id)
    item = (
        db.query(ShopRackItem)
        .filter(ShopRackItem.id == item_id, ShopRackItem.rack_id == rack.id, ShopRackItem.active.is_(True))
        .first()
    )
    if not item:
        raise NotFound("Rack item not found")
    item.active = False
    audit.record(db, user, "shop_rack.item_removed", "shop_rack", rack.id, {"item_id": item.id})
    db.commit()
    return None


@seller_router.post("/products/{product_id}/qr", status_code=201)
def create_product_qr(
    product_id: str,
    payload: ProductQrIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    product = (
        db.query(Product)
        .filter(Product.id == product_id, Product.seller_id == seller.id)
        .first()
    )
    if not product:
        raise NotFound("Product not found")
    if payload.product_variant_id:
        variant = (
            db.query(ProductVariant)
            .filter(ProductVariant.id == payload.product_variant_id, ProductVariant.product_id == product.id)
            .first()
        )
        if not variant:
            raise ValidationError("Variant does not belong to this product")
    raw_token = _token()
    identity = ProductQrIdentity(
        seller_id=seller.id,
        product_id=product.id,
        product_variant_id=payload.product_variant_id,
        public_token_hash=_token_hash(raw_token),
    )
    db.add(identity)
    audit.record(db, user, "product_qr.created", "product", product.id, {
        "product_variant_id": payload.product_variant_id,
    })
    db.commit()
    return {
        "id": identity.id,
        "product_id": product.id,
        "product_variant_id": payload.product_variant_id,
        "status": identity.status,
        "qr_path": f"/qr/products/{raw_token}",
        "qr_svg_data_uri": _qr_data_uri(f"/qr/products/{raw_token}"),
    }


@seller_router.get("/analytics")
def qr_analytics(seller: CurrentSeller, db: Session = Depends(get_db)):
    rows = (
        db.query(ShopQrEvent.event_type, ShopQrEvent.rack_id, ShopQrEvent.product_id)
        .filter(ShopQrEvent.seller_id == seller.id)
        .all()
    )
    totals: dict[str, int] = {}
    for event_type, _rack_id, _product_id in rows:
        totals[event_type] = totals.get(event_type, 0) + 1
    return {"totals": totals, "evidence_note": "QR scans and views are engagement events, not proof of payment or sale."}


def _public_product(db: Session, product: Product, variant: ProductVariant | None = None) -> dict:
    variants = [variant] if variant else db.query(ProductVariant).filter(ProductVariant.product_id == product.id).order_by(ProductVariant.name).all()
    return {
        "id": product.id,
        "name": product.name,
        "description": product.description,
        "price_paise": variant.price_paise if variant and variant.price_paise else product.price_paise,
        "unit": product.unit,
        "stock_status": variant.stock_status if variant else product.stock_status,
        "variant": (
            {"id": variant.id, "name": variant.name, "sku": variant.sku, "price_paise": variant.price_paise}
            if variant else None
        ),
        "variants": [
            {"id": item.id, "name": item.name, "sku": item.sku, "price_paise": item.price_paise, "stock_status": item.stock_status}
            for item in variants
        ],
    }



@seller_router.get("/racks/{rack_id}/items")
def list_rack_items(rack_id: str, seller: CurrentSeller, db: Session = Depends(get_db)):
    rack = _rack_owned(db, seller.id, rack_id)
    rows = (
        db.query(ShopRackItem, Product, ProductVariant)
        .join(Product, Product.id == ShopRackItem.product_id)
        .outerjoin(ProductVariant, ProductVariant.id == ShopRackItem.product_variant_id)
        .filter(ShopRackItem.rack_id == rack.id, ShopRackItem.active.is_(True))
        .order_by(ShopRackItem.sort_order, Product.name)
        .all()
    )
    return [
        {
            "id": item.id,
            "product_id": product.id,
            "product_name": product.name,
            "product_variant_id": variant.id if variant else None,
            "variant_name": variant.name if variant else "",
            "sort_order": item.sort_order,
        }
        for item, product, variant in rows
    ]


@seller_router.post("/racks/{rack_id}/rotate-qr")
def rotate_rack_qr(
    rack_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    rack = _rack_owned(db, seller.id, rack_id)
    raw_token = _token()
    rack.public_token_hash = _token_hash(raw_token)
    audit.record(db, user, "shop_rack.qr_rotated", "shop_rack", rack.id)
    db.commit()
    return {
        "rack_id": rack.id,
        "qr_path": f"/qr/racks/{raw_token}",
        "qr_svg_data_uri": _qr_data_uri(f"/qr/racks/{raw_token}"),
    }


@seller_router.delete("/products/{product_id}/qr/{qr_id}", status_code=204)
def revoke_product_qr(
    product_id: str,
    qr_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    identity = (
        db.query(ProductQrIdentity)
        .filter(
            ProductQrIdentity.id == qr_id,
            ProductQrIdentity.product_id == product_id,
            ProductQrIdentity.seller_id == seller.id,
            ProductQrIdentity.status == "active",
        )
        .first()
    )
    if not identity:
        raise NotFound("Product QR code not found")
    identity.status = "revoked"
    audit.record(db, user, "product_qr.revoked", "product", product_id, {"qr_id": qr_id})
    db.commit()
    return None


def _public_checkout_website(db: Session, seller_id: str) -> dict | None:
    from app.models import SellerWebsite

    website = (
        db.query(SellerWebsite)
        .filter(SellerWebsite.seller_id == seller_id, SellerWebsite.status == "published")
        .first()
    )
    if not website:
        return None
    return {
        "slug": website.slug,
        "mode": website.mode,
        "accept_orders": bool(website.accept_orders),
        "checkout_enabled": website.mode == "minuteway" and bool(website.accept_orders),
    }


@public_router.get("/racks/{token}")
def resolve_rack_qr(token: str, db: Session = Depends(get_db)):
    if len(token) < 32 or len(token) > 128:
        raise NotFound("QR code not found")
    rack = (
        db.query(ShopRack)
        .filter(ShopRack.public_token_hash == _token_hash(token), ShopRack.status == "active")
        .first()
    )
    if not rack:
        raise NotFound("QR code not found")
    db.add(ShopQrEvent(seller_id=rack.seller_id, rack_id=rack.id, event_type="qr.rack_scan", source="rack"))
    items = (
        db.query(ShopRackItem, Product, ProductVariant)
        .join(Product, Product.id == ShopRackItem.product_id)
        .outerjoin(ProductVariant, ProductVariant.id == ShopRackItem.product_variant_id)
        .filter(
            ShopRackItem.rack_id == rack.id,
            ShopRackItem.active.is_(True),
            Product.seller_id == rack.seller_id,
            Product.status == "active",
        )
        .order_by(ShopRackItem.sort_order, Product.name)
        .all()
    )
    db.commit()
    products = [_public_product(db, product, variant) for _item, product, variant in items]
    return {
        "rack": {"name": rack.name, "description": rack.description},
        "website": _public_checkout_website(db, rack.seller_id),
        "products": products,
    }


@public_router.get("/products/{token}")
def resolve_product_qr(token: str, db: Session = Depends(get_db)):
    if len(token) < 32 or len(token) > 128:
        raise NotFound("QR code not found")
    identity = (
        db.query(ProductQrIdentity)
        .filter(ProductQrIdentity.public_token_hash == _token_hash(token), ProductQrIdentity.status == "active")
        .first()
    )
    if not identity:
        raise NotFound("QR code not found")
    product = (
        db.query(Product)
        .filter(Product.id == identity.product_id, Product.seller_id == identity.seller_id, Product.status == "active")
        .first()
    )
    if not product:
        raise NotFound("Product not found")
    variant = None
    if identity.product_variant_id:
        variant = (
            db.query(ProductVariant)
            .filter(ProductVariant.id == identity.product_variant_id, ProductVariant.product_id == product.id)
            .first()
        )
        if not variant:
            raise NotFound("Product variant not found")
    db.add(ShopQrEvent(
        seller_id=identity.seller_id,
        product_id=product.id,
        product_variant_id=identity.product_variant_id,
        event_type="qr.product_scan",
        source="product",
    ))
    db.commit()
    return {
        "product": _public_product(db, product, variant),
        "website": _public_checkout_website(db, identity.seller_id),
    }
