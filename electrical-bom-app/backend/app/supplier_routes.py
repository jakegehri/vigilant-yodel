from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Supplier
from pydantic import BaseModel
from typing import Optional
from fastapi import HTTPException
from sqlalchemy import func
from app.models import Supplier, SupplierQuote

router = APIRouter()

# Pydantic model for incoming supplier data
class SupplierCreate(BaseModel):
    name: str
    contact_email: Optional[str] = None
    phone: Optional[str] = None
    notes: Optional[str] = None

@router.post("/suppliers/")
def create_supplier(supplier: SupplierCreate, db: Session = Depends(get_db)):
    existing = db.query(Supplier).filter(Supplier.name == supplier.name).first()
    if existing:
        return {"error": f"Supplier '{supplier.name}' already exists."}
    
    new_supplier = Supplier(
        name=supplier.name,
        contact_email=supplier.contact_email,
        phone=supplier.phone,
        notes=supplier.notes
    )
    db.add(new_supplier)
    db.commit()
    db.refresh(new_supplier)
    return new_supplier


@router.get("/suppliers/{supplier_id}")
def get_supplier_profile(supplier_id: int, db: Session = Depends(get_db)):
    """
    Get supplier profile with quote history and pricing metrics.
    """
    # Fetch supplier
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")

    # Get all quotes for this supplier
    quotes = db.query(SupplierQuote).filter(SupplierQuote.supplier_id == supplier_id).all()

    # Group quotes by part number or item name
    item_data = {}
    for q in quotes:
        key = q.part_number or q.item
        if key not in item_data:
            item_data[key] = {
                "item": q.item,
                "part_number": q.part_number,
                "quotes": [],
                "unit_prices": []
            }
        item_data[key]["quotes"].append({
            "bom_name": q.bom_name,
            "unit_price": q.unit_price,
            "total_price": q.total_price,
            "qty": q.qty
        })
        if q.unit_price:
            item_data[key]["unit_prices"].append(q.unit_price)

    # Calculate summary stats
    item_summary = []
    for key, data in item_data.items():
        prices = data["unit_prices"]
        avg_price = sum(prices) / len(prices) if prices else None
        latest_price = prices[-1] if prices else None

        item_summary.append({
            "item": data["item"],
            "part_number": data["part_number"],
            "quote_count": len(data["quotes"]),
            "average_unit_price": round(avg_price, 4) if avg_price else None,
            "latest_unit_price": round(latest_price, 4) if latest_price else None,
            "quotes": data["quotes"]
        })

    return {
        "supplier": {
            "id": supplier.id,
            "name": supplier.name,
            "contact_email": supplier.contact_email,
            "phone": supplier.phone,
            "notes": supplier.notes
        },
        "item_history": item_summary
    }


