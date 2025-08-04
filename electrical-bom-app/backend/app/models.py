from sqlalchemy import Column, Integer, String, Float, Text, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()

class BOMItem(Base):
    __tablename__ = "bom_items"

    id = Column(Integer, primary_key=True, index=True)
    bom_name = Column(String, index=True)
    item = Column(String)
    qty = Column(Integer)
    description = Column(String)
    part_number = Column(String)

class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    contact_email = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    notes = Column(Text, nullable=True)

class SupplierQuote(Base):
    __tablename__ = "supplier_quotes"
    id = Column(Integer, primary_key=True, index=True)
    bom_name = Column(String)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"))
    item = Column(String)
    description = Column(String)
    part_number = Column(String)
    qty = Column(Integer)
    unit_price = Column(Float)
    total_price = Column(Float)

    supplier = relationship("Supplier", back_populates="quotes")

Supplier.quotes = relationship("SupplierQuote", back_populates="supplier")