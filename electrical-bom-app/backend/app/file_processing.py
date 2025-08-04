import pandas as pd
import pdfplumber
import os
from difflib import get_close_matches

def fuzzy_match_column(possible_names, actual_headers):
    """
    Matches a standard field to the closest actual column header.
    Returns the best match or None.
    """
    match = get_close_matches(possible_names, actual_headers, n=1, cutoff=0.6)
    return match[0] if match else None
    

def parse_excel_flexible(file_path):
    """
    Parses an Excel file and extracts BOM line items with fuzzy header matching.
    Supports optional pricing fields. Returns list of dictionaries or error dict.
    """
    try:
        df = pd.read_excel(file_path)
    except Exception as e:
        return {"error": f"Failed to read Excel: {str(e)}"}

    # Define possible fuzzy aliases for each desired field
    desired_fields = {
        "item": ["item", "part", "component", "product", "name"],
        "qty": ["qty", "quantity", "amount", "count", "units"],
        "description": ["description", "desc", "details", "specs"],
        "part_number": ["part number", "part no", "sku", "code", "catalog"],
        "unit_price": ["unit price", "price per unit", "unit cost", "cost ea."],
        "total_price": ["total price", "line total", "extended price", "total cost"]
    }

    # Try to map each standard field name to an actual column name in the Excel file
    column_map = {}
    lower_cols = [col.lower().strip() for col in df.columns]

    for std_field, aliases in desired_fields.items():
        match = get_close_matches(
            word=std_field,
            possibilities=lower_cols + aliases,
            n=1,
            cutoff=0.6
        )
        if match:
            for col in df.columns:
                if col.lower().strip() == match[0]:
                    column_map[std_field] = col
                    break

    # Check that required fields are present
    required = ["item", "qty", "description", "part_number"]
    missing = [f for f in required if f not in column_map]
    if missing:
        return {"error": f"Missing required columns: {', '.join(missing)}"}

    # Build the list of parsed BOM line items
    bom_items = []
    for _, row in df.iterrows():
        try:
            bom_items.append({
                "item": str(row[column_map["item"]]),
                "qty": int(row[column_map["qty"]]),
                "description": str(row[column_map["description"]]),
                "part_number": str(row[column_map["part_number"]]),
                "unit_price": float(row[column_map["unit_price"]]) if "unit_price" in column_map else 0.0,
                "total_price": float(row[column_map["total_price"]]) if "total_price" in column_map else 0.0
            })
        except Exception as e:
            print("Skipping invalid row:", row, "due to error:", e)

    return bom_items

def parse_pdf(file_path: str):
    """Reads a tabular BOM from PDF using pdfplumber."""
    try:
        line_items = []
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                table = page.extract_table()
                if table:
                    headers = table[0]
                    for row in table[1:]:
                        item = dict(zip(headers, row))
                        line_items.append(item)
        return line_items
    except Exception as e:
        return {"error": f"Failed to read PDF: {e}"}
