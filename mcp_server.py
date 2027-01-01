import re
from calendar import calendar,monthrange
from datetime import date,timedelta,datetime
from zoneinfo import ZoneInfo
from mcp.server.fastmcp import FastMCP
from app import get_db
mcp = FastMCP("mcp_server")
from app import SessionLocal,Apartment,Booking
from sqlalchemy import select,or_,and_
from sqlalchemy.orm import selectinload
from fastapi import Query
from pypdf import PdfReader
from pathlib import Path



@mcp.tool()
def Create_Booking(apartment_id : int, ends_date : date, user_id : int):
    """Book an available apartment for the user. Only call when the user confirms a booking. Pass the exact `apartment_id` from previous apartments detials conversation 
      and `ends_date` in YYYY-MM-DD format. Do not ask the user for `user_id` as it is injected automatically by the backend.
      
    Create a new apartment booking for the user.
    CRITICAL: You MUST pass the exact `apartment_id` of the most recently presented, active (`is_active: true`) apartment from the latest search result.
    NEVER reuse an `apartment_id` from an earlier booking or an inactive (`is_active: false`) apartment.
    If the user says "this apartment" or "this one", strictly use the apartment shown in the immediately preceding turn.
    """
    db = SessionLocal()
    try:
        if ends_date<=date.today():
            raise ValueError("ends date must be greater than today date")
        apartment = db.query(Apartment).filter(Apartment.id==apartment_id).first()
        if not apartment:
            return {"status" : 404, "detail" : "This Apartment Not Found"}
        if apartment.is_active!=True:
            return {"status" : 409, "detail" : "This Apartment Already Booked"}
        apartment.is_active=False
        booking = Booking(ends_date = ends_date, pay_per_month = apartment.rent_amount_monthly, apartment_id=apartment_id, user_id=user_id)
        
        db.add(booking)
        db.commit()
        db.refresh(booking)
        return booking
    except Exception as e:
        return f"Something went wrong | detail : {e}"
    finally:
        db.close()

@mcp.tool()
def years_calculator(years: int) -> dict:
    if years < 0:
        raise ValueError("years must be non-negative")

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    total_months = (today.year * 12 + (today.month - 1)) + (years * 12)
    target_year = total_months // 12
    target_month = (total_months % 12) + 1
    last_day = calendar.monthrange(target_year, target_month)[1]
    end_date = date(target_year, target_month, min(today.day, last_day))

    return {
        "check_in": today.isoformat(),
        "check_out": end_date.isoformat(),
        "year": target_year,
    }

@mcp.tool()
def months_calculator(months: int) -> dict:
    if months < 0:
        raise ValueError("months must be non-negative")

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    total_months = (today.year * 12 + (today.month - 1)) + months
    target_year = total_months // 12
    target_month = (total_months % 12) + 1
    last_day = calendar.monthrange(target_year, target_month)[1]
    end_date = date(target_year, target_month, min(today.day, last_day))

    return {
        "check_in": today.isoformat(),
        "check_out": end_date.isoformat(),
        "month_number": target_month,
    }

@mcp.tool()
def get_checkout_date(days: int) -> str:
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    return (today + timedelta(days=days)).isoformat()


@mcp.tool()
def Search_Apartments(
    q : str|None = Query(default=None, min_length=1, max_length=100),
    location : str|None = None,
    bhk : int|None = None,
    floor : int|None = None,
    min_rent : int|None = Query(default=None, ge=0),
    max_rent : int|None = Query(default=None, ge=0),
    limit : int = Query(default=20, ge=0, le=100),
    offset : int = Query(default=0, le=0)
):
    """Search available apartments based on user filters. Put city, state, or area names in `location`, room count in `bhk`, and budget in `min_rent`/`max_rent`. Only use `q` for extra keywords 
    (e.g., 'furnished', 'balcony')—never put generic words like 'apartment' or 'flat' in `q`. Do not call without at least one filter."""
    db = SessionLocal()
    stmt = (
        select(Apartment).
        options(selectinload(Apartment.images))
    )

    conditions = []
    if location :
        conditions.append(Apartment.location.ilike(f"%{location.strip()}%"))
    if bhk is not None:
        conditions.append(Apartment.bhk==bhk)
    if floor is not None:
        conditions.append(Apartment.floor==floor)
    if min_rent is not None:
        conditions.append(Apartment.rent_amount_monthly>=min_rent)
    if max_rent is not None:
        conditions.append(Apartment.rent_amount_monthly<=max_rent)
    if q:
        pattern = f"%{q.strip()}%"

        conditions.append(
            or_(
                Apartment.title.ilike(pattern),
                Apartment.description.ilike(pattern),
                Apartment.location.ilike(pattern),
            )
        )
    if not conditions:
        return {"status_code" : 400, "detail" : "Please fill up any input to see result"}
        
    stmt = stmt.where(and_(*conditions))
    try:
        apartments = stmt.order_by(Apartment.id.desc()).limit(limit).offset(offset)
        rows = db.scalars(apartments).all()
        return [
            {"id" : apt.id,
             "title" : apt.title,
             "description" : apt.description,
             "location" : apt.location,
             "bhk" : apt.bhk,
             "floor" : apt.floor,
             "rent_amount_monthly" : apt.rent_amount_monthly,
             "is_active" : apt.is_active,
             "created_at" : apt.created_at,
             "user_id" : apt.user_id,
             "Images" : [{
                 "img_url" : img.img_url
             }for img in apt.images] }
             
            for apt in rows
        ]
    except Exception as e:
        db.rollback()
        return f"Something went wrong | detail : {e}"
    finally:
        db.close()


# RAG instruments
def extract_pdf_text(pdf_path:str)->str:
    path = Path(str(pdf_path))

    if not path.exists():
        raise FileNotFoundError(f"Provided file can't exist | File info : {path.resolve()}")
    if path.suffix.lower() != ".pdf":
        raise ValueError(f"Provided file is not a PDF file | File info : {path.name}")

    reader = PdfReader(path)
    pages_content = []
    for page_number,page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""

        clean_text = " ".join(raw_text.split())

        if clean_text:
            pages_content.append(f"page[{page_number}] {clean_text}")

    if not pages_content:
        raise ValueError(f"Can't extract any text from PDF file , may be no text inside")
    return "\n\n".join(pages_content)

def text_to_chunks(text:str, max_words:int=120, overlap_words:int=25):
    words = text.split()
    step = max_words-overlap_words
    chunk_id = 1
    chunks_content= []
    for start in range(0,len(words),step):
        end = start + max_words
        chunk_words = words[start:end]

        chunks_content.append({
            "chunk_id" : chunk_id,
            "chunk_len" : len(chunk_words),
            "chunk_text" : " ".join(chunk_words),
        })
        chunk_id+=1
    return chunks_content

def retrieve_content(chunks:list[dict], qustion:str, top_k:int=2):
    qustion_words = set(re.findall(r"\b\w+\b",qustion.lower()))

    if not qustion_words:
        return []
    scored_chunk = []
    for chunk in chunks:
        clean_chunk = set(re.findall(r"\b\w+\b",chunk['chunk_text'].lower()))

        match = len(qustion_words.intersection(clean_chunk))

        scored_chunk.append((match,chunk))

    scored_chunk.sort(key=lambda item:item[0],reverse=True)
    return[chunk for _,chunk in scored_chunk[:top_k]]

def text_cnt_chunk(pdf_path:str):
    text = extract_pdf_text(pdf_path=pdf_path)
    return text_to_chunks(text=text)

@mcp.tool()
def chunk_cnt_retrieve(question:str,pdf_path:str = "Aparo.pdf"): # replace pdfpath value with your own PDF file name, yourpdfname.pdf
    chunks = text_cnt_chunk(pdf_path=pdf_path)
    return retrieve_content(chunks=chunks,qustion=question)

if __name__=='__main__':
    mcp.run(transport="stdio")



