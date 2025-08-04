from fastapi import FastAPI, UploadFile, File, Depends, Form, APIRouter, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import shutil, os
from app.file_processing import parse_pdf
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from app.models import Base, BOMItem, SupplierQuote
from typing import Optional
from app.file_processing import parse_excel_flexible as parse_excel
from app.database import get_db, engine
from collections import defaultdict
from app.models import Supplier
from pydantic import BaseModel
from app import models

app = FastAPI()

models.Base.metadata.create_all(bind=engine)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)

SQLALCHEMY_DATABASE_URL = "sqlite:///./db.sqlite3"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base.metadata.create_all(bind=engine)

# Create tables
Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

UPLOAD_DIR = "backend/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

@app.post("/upload-internal-bom/")
def upload_internal_bom(
    file: UploadFile = File(...),
    bom_name: str = Form(...),
    db: Session = Depends(get_db)
):
    existing_items = db.query(BOMItem).filter(BOMItem.bom_name == bom_name).first()
    if existing_items:
        raise HTTPException(status_code=400, detail=f"A BOM named '{bom_name}' already exists.")
    
    file_path = os.path.join(UPLOAD_DIR, file.filename)
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    ext = file.filename.split(".")[-1].lower()
    if ext in ["xlsx", "xls"]:
        parsed = parse_excel(file_path)
    elif ext == "pdf":
        parsed = parse_pdf(file_path)
    else:
        return {"error": "Unsupported file type"}

    # Save to DB
    db = SessionLocal()
    for entry in parsed:
        item = BOMItem(
            bom_name=bom_name,
            item=entry.get("Item", ""),
            qty=entry.get("Qty", 0),
            description=entry.get("Description", ""),
            part_number=entry.get("Part Number", "")
        )
        db.add(item)
    db.commit()
    db.close()

    return {
        "filename": file.filename,
        "saved_items": len(parsed),
        "bom_name": bom_name
    }


@app.get("/bom")
def read_bom(bom_name: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(BOMItem)
    if bom_name:
        query = query.filter(BOMItem.bom_name == bom_name)
    items = query.all()
    return [
        {
            "id": item.id,
            "bom_name": item.bom_name,
            "item": item.item,
            "qty": item.qty,
            "description": item.description,
            "part_number": item.part_number
        }
        for item in items
    ]

@app.post("/upload-supplier-bom/")
async def upload_supplier_bom(
    file: UploadFile = File(...),
    bom_name: str = Form(...),            # BOM to associate this quote with
    supplier_name: str = Form(...)        # Name of the supply house
):
    """
    Upload a priced supplier BOM (PDF or Excel) and match it to an internal BOM.
    """
    file_path = os.path.join(UPLOAD_DIR, file.filename)
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    ext = file.filename.split(".")[-1].lower()
    if ext in ["xlsx", "xls"]:
        parsed = parse_excel(file_path)  # Reuse Excel parser
    elif ext == "pdf":
        parsed = parse_pdf(file_path)
    else:
        return {"error": "Unsupported file type"}

    if "error" in parsed:
        return parsed

    # Store supplier quotes in the database
    db = SessionLocal()
    added = 0
    for row in parsed:
        try:
            quote = SupplierQuote(
                bom_name=bom_name,
                supplier_name=supplier_name,
                item=row.get("Item", ""),
                description=row.get("Description", ""),
                part_number=row.get("Part Number", ""),
                qty=int(row.get("Qty", 0)),
                unit_price=float(row.get("Unit Price", 0)),
                total_price=float(row.get("Total Price", 0))
            )
            db.add(quote)
            added += 1
        except Exception as e:
            print("Skipping invalid row:", row)

    db.commit()
    db.close()

    return {
        "supplier": supplier_name,
        "bom_name": bom_name,
        "quotes_saved": added
    }

@app.get("/boms")
def list_boms(db: Session = Depends(get_db)):
    """
    Returns a list of unique BOM names that have been uploaded.
    """
    # Query all distinct BOM names from the bom_items table
    results = db.query(BOMItem.bom_name).distinct().all()

    # Flatten the results from list of tuples to a simple list
    bom_names = [r[0] for r in results if r[0]]

    return {"available_boms": bom_names}


@app.get("/bom-comparison")
def compare_supplier_quotes(bom_name: str, db: Session = Depends(get_db)):
    """
    Compare all supplier quotes for a given BOM name.
    Returns each BOM item and all matching supplier prices.
    """
    # Get internal BOM items
    internal_items = db.query(BOMItem).filter(BOMItem.bom_name == bom_name).all()
    if not internal_items:
        return {"error": f"No internal BOM found for '{bom_name}'."}

    # Get all supplier quotes for this BOM
    quotes = db.query(SupplierQuote).filter(SupplierQuote.bom_name == bom_name).all()

    # Organize quotes by part number (fallback to item name if needed)
    from collections import defaultdict
    quote_lookup = defaultdict(list)
    for q in quotes:
        key = q.part_number.strip().lower() if q.part_number else q.item.strip().lower()
        quote_lookup[key].append({
            "supplier_name": q.supplier_name,
            "unit_price": q.unit_price,
            "total_price": q.total_price
        })

    # Build comparison output
    results = []
    for item in internal_items:
        key = item.part_number.strip().lower() if item.part_number else item.item.strip().lower()
        results.append({
            "Item": item.item,
            "Qty": item.qty,
            "Part Number": item.part_number,
            "Suppliers": quote_lookup.get(key, [])
        })

    return results

@app.get("/bom-rollup")
def supplier_rollup(bom_name: str, db: Session = Depends(get_db)):
    """
    Returns total cost per supplier and best supplier per item for a given BOM.
    """
    # Get internal BOM items
    internal_items = db.query(BOMItem).filter(BOMItem.bom_name == bom_name).all()
    if not internal_items:
        return {"error": f"No internal BOM found for '{bom_name}'."}

    # Get all supplier quotes for this BOM
    quotes = db.query(SupplierQuote).filter(SupplierQuote.bom_name == bom_name).all()

    # Organize total cost per supplier
    supplier_totals = defaultdict(float)

    # Track best price per line item
    best_prices = {}

    for item in internal_items:
        key = item.part_number.strip().lower() if item.part_number else item.item.strip().lower()
        item_quotes = [
            q for q in quotes
            if (q.part_number and q.part_number.strip().lower() == key) or
               (q.item and q.item.strip().lower() == key)
        ]

        if not item_quotes:
            continue

        # Find best supplier for this item
        best = min(item_quotes, key=lambda q: q.unit_price if q.unit_price > 0 else float('inf'))
        best_prices[key] = {
            "Item": item.item,
            "Qty": item.qty,
            "Part Number": item.part_number,
            "Best Supplier": best.supplier_name,
            "Best Unit Price": best.unit_price
        }

        # Add up total per supplier
        for q in item_quotes:
            supplier_totals[q.supplier_name] += (
                q.total_price if q.total_price else q.unit_price * item.qty
            )

    return {
        "supplier_totals": dict(supplier_totals),
        "best_supplier_per_item": list(best_prices.values())
    }

router = APIRouter()

from app.supplier_routes import router as supplier_router
app.include_router(supplier_router)