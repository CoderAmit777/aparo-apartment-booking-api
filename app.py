import os
import jwt
import uuid
from datetime import datetime,timezone,timedelta,date
from dotenv import load_dotenv
from pydantic import BaseModel,ConfigDict,field_validator,Field,model_validator
from pwdlib import PasswordHash
from fastapi import FastAPI, Depends,HTTPException,status,Query,Request
from fastapi.security import OAuth2PasswordBearer,OAuth2PasswordRequestForm
from sqlalchemy import create_engine, Column, Integer, String, Text, ForeignKey, DateTime, func, Date,Boolean,select,and_,or_
from sqlalchemy.orm import sessionmaker,DeclarativeBase,Mapped,mapped_column,Session,relationship,selectinload
from agent_helper import call_gemini
import sys
from mcp import StdioServerParameters,ClientSession
from mcp.client.stdio import stdio_client
from contextlib import asynccontextmanager
from google.genai import types

load_dotenv()

DATABASE_URL = os.environ.get("DB_URL")
SECRET_KEY = os.environ.get("KEY")
ALGORITHM = os.environ.get("ALGO")
TOKEN_EXPIRE_TIME = 60



engine = create_engine(DATABASE_URL,pool_pre_ping=True,pool_recycle=300)
SessionLocal = sessionmaker(autoflush=False, autocommit=False, bind=engine)

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "User_data"

    id : Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username : Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    email : Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    hashed_password : Mapped[str] = mapped_column(String(200), nullable=False)

class Apartment(Base):
    __tablename__ = "Apartment_list"

    id : Mapped[int] = mapped_column(Integer, primary_key=True)
    title : Mapped[str] = mapped_column(String(255), nullable=False)
    description : Mapped[str] = mapped_column(Text, nullable=False)
    location : Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    bhk : Mapped[int] = mapped_column(Integer, nullable=False)
    floor : Mapped[int] = mapped_column(Integer, nullable=False)
    rent_amount_monthly : Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    is_active : Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at : Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user_id : Mapped[int] = mapped_column(ForeignKey("User_data.id", ondelete="CASCADE"), index=True, nullable=False)
    images : Mapped[list["ApartmentImages"]] = relationship(back_populates="apartment", cascade="all, delete-orphan", order_by="ApartmentImages.sort_order")

class Booking(Base):
    __tablename__ = "booking_data"

    id : Mapped[int] = mapped_column(Integer, primary_key=True)
    starts_date : Mapped[date] = mapped_column(Date, default=date.today())
    ends_date : Mapped[date] = mapped_column(Date, nullable=False)
    pay_per_month : Mapped[int] = mapped_column(Integer, nullable=False)
    apartment_id : Mapped[int] = mapped_column(ForeignKey("Apartment_list.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id : Mapped[int] = mapped_column(ForeignKey("User_data.id", ondelete="CASCADE"), index=True, nullable=False)
    booking_created_at : Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class TokenBlocked(Base):
    __tablename__ = "Blocklist_tokens"
    id : Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    jti : Mapped[str] = mapped_column(String(200), nullable=False)
    created_at : Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class ApartmentImages(Base):
    __tablename__ = "apartment_images"

    id : Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    apartment_id : Mapped[int] = mapped_column(ForeignKey("Apartment_list.id", ondelete="CASCADE"), index=True, nullable=False)
    img_url : Mapped[str] = mapped_column(String(500), nullable=False)
    is_cover : Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order : Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    apartment : Mapped["Apartment"] = relationship(back_populates="images")

class AiChat(Base):
    __tablename__ = "Ai_Chat_History"
    id : Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    role : Mapped[str] = mapped_column(String(20), nullable=False)
    content : Mapped[str] = mapped_column(Text, nullable=False)
    user_id : Mapped[int] = mapped_column(ForeignKey("User_data.id", ondelete="CASCADE"),index=True, nullable=False)
    created_at : Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

class UserCreate(BaseModel):
    username : str
    email : str
    password : str

class UserOut(BaseModel):
    id : int
    username : str 
    email : str
    model_config = ConfigDict(from_attributes=True)

class Token(BaseModel):
    access_token : str
    token_type : str 


class ImageCreate(BaseModel):
    img_url : str
    is_cover : bool

class ImageOut(BaseModel):
    img_url : str

    model_config = ConfigDict(from_attributes=True)



class ApartmentCreate(BaseModel):
    images : list[ImageCreate] = Field(default_factory=list,json_schema_extra={"example": [{"img_url": "a.jpg", "is_cover": True}]})
    title : str
    description : str
    location : str
    bhk : int
    floor : int
    rent_amount_monthly : int
    is_active : bool

    @model_validator(mode="after")
    def cheak_images_cover(self):
        is_cover = sum(1 for img in self.images if img.is_cover)
        if is_cover>1:
            raise ValueError("only one image cover can be True")
        return self
        


class ApartmentUpdate(BaseModel):
    title : str|None = None
    description : str|None = None
    location : str|None = None
    bhk : str|None = None
    floor : int|None = None
    rent_amount_monthly : int|None = None
    is_active : bool|None = None



class ApartmentOut(BaseModel):
    images : list[ImageOut] = []
    id : int
    title : str
    description : str
    location : str
    bhk : int
    floor : int
    rent_amount_monthly : int
    is_active : bool
    created_at : datetime
    user_id : int

    model_config = ConfigDict(from_attributes=True)




class BookCreate(BaseModel):
    ends_date : date
    @field_validator("ends_date")
    @classmethod
    def cheak_end_date(cls, value):
        if value <= date.today():
            raise ValueError("ends date must be greater than today date")
        return value

class BookOut(BaseModel):
    id : int
    starts_date : date
    ends_date : date
    pay_per_month : int
    apartment_id : int
    user_id : int
    booking_created_at : datetime

    model_config = ConfigDict(from_attributes=True)

password_hash = PasswordHash.recommended()
oauth2_schema = OAuth2PasswordBearer(tokenUrl="/auth/login")

def hash_password(password:str)->str:
    return password_hash.hash(password)

def verify_password(plain_password, hash_password):
    return password_hash.verify(plain_password, hash_password)

def create_access_token(data: dict)->str:
    payload = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_EXPIRE_TIME)
    payload.update({"exp" : expire})
    payload.update({"jti" : str(uuid.uuid4())})
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(Token : str = Depends(oauth2_schema), db : Session = Depends(get_db)):
    pack_error = HTTPException(
        status_code=401,
        detail= "Invailed token",
        headers= {"WWW-Authenticate" : "Bearer"},
    )
    try:
        user = jwt.decode(Token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = user.get("sub")
        jti = user.get("jti")
        if user_id is None or jti is None:
            raise pack_error
        uid = int(user_id)
    except(jwt.PyJWTError, ValueError, TypeError):
        raise pack_error
    is_revoked = db.query(TokenBlocked).filter(TokenBlocked.jti==jti).first()
    if is_revoked:
        raise pack_error
    
    user_exist = db.query(User).filter(User.id == uid).first()
    if user_exist is None:
        raise pack_error
    return user_exist

#<<<<<<<<<<<< async_lifespan_and_mcp >>>>>>>>>>>>

@asynccontextmanager
async def lifespan(app : FastAPI):
    server_params = StdioServerParameters(
       command=sys.executable,
       args=["mcp_server.py"],
       env=os.environ.copy(),
    )

    async with stdio_client(server_params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools = await session.list_tools()

            declaration = [types.FunctionDeclaration(
                name = t.name,
                description=t.description,
                parameters_json_schema=t.inputSchema
            )for t in tools.tools]


            app.state.mcp_session = session
            app.state.gemini_tools = [types.Tool(function_declarations=declaration)]
            yield


app = FastAPI(title="Aparo (Apartment Booking API)",version="1.0.0",lifespan=lifespan)

#<<<<<<<<<<<<<<<<<<_ROUTE-START_>>>>>>>>>>>>>>>>>>>>>>>

@app.post("/auth/register", status_code=status.HTTP_201_CREATED)
def Register(payload : UserCreate, db : Session = Depends(get_db)):
    email_exist = db.query(User).filter(User.email == payload.email).first()
    username_exist = db.query(User).filter(User.username == payload.username).first()
    if email_exist:
        raise HTTPException(status_code=409, detail="Email Already Registered!")
    if username_exist:
        raise HTTPException(status_code=409, detail="Username Already Taken!")

    hashed_password = hash_password(payload.password)
    user = User(username = payload.username, email = payload.email, hashed_password=hashed_password)
    
    db.add(user)
    db.commit()
    return {"Msg" : "Registration Successfull"}

@app.post("/auth/login", status_code=status.HTTP_200_OK)
def Login(from_data : OAuth2PasswordRequestForm = Depends(), db : Session = Depends(get_db)):
    user_exist = db.query(User).filter(User.username == from_data.username).first()
    if not user_exist:
        raise HTTPException(status_code=401, detail="Unauthorized Please Register First")
    verified_password = verify_password(from_data.password, user_exist.hashed_password)
    if not verified_password :
        raise HTTPException(status_code=403, detail="Incorrect Password Try Again")

    access_token = create_access_token({"sub" : str(user_exist.id)})
    return {"access_token" : access_token, "token_type" : "bearer"}


@app.get("/apartments", response_model=list[ApartmentOut])
def Get_All_Apartments(db : Session = Depends(get_db)):
    stmt = (
        select(Apartment).
        options(selectinload(Apartment.images)).
        order_by(Apartment.id.desc())
    )

    apartments = db.scalars(stmt).all()
    if not apartments:
        raise HTTPException(status_code=404, detail="Apartments Not Available")
    return apartments

@app.post("/apartment", response_model=ApartmentOut, status_code=status.HTTP_201_CREATED)
def Add_your_Apartment(payload : ApartmentCreate, db : Session = Depends(get_db), current_user : User = Depends(get_current_user)):
    apt = Apartment(**payload.model_dump(exclude={"images"}), user_id = current_user.id)

    for idx,img in enumerate(payload.images):
        apt.images.append(ApartmentImages(
            img_url=img.img_url,
            is_cover = img.is_cover,
            sort_order = idx
        ))

    db.add(apt)
    db.commit()
    db.refresh(apt)
    return apt


@app.get("/apartment", response_model=list[ApartmentOut])
def your_apartment_post_history(db : Session = Depends(get_db), current_user : User = Depends(get_current_user)):
    stmt = (
        select(Apartment).
        options(selectinload(Apartment.images)).
        where(Apartment.user_id==current_user.id).
        order_by(Apartment.id.desc())
    )

    apartment = db.scalars(stmt).all()
    if not apartment:
        raise HTTPException(status_code=404, detail="Post History Not Available")
    return apartment


@app.get("/apartmentBySearch", response_model=list[ApartmentOut])
def Search_Apartments(
    db : Session = Depends(get_db),
    q : str|None = Query(default=None, min_length=1, max_length=100),
    location : str|None = None,
    bhk : int|None = None,
    floor : int|None = None,
    min_rent : int|None = Query(default=None, ge=0),
    max_rent : int|None = Query(default=None, ge=0),
    limit : int = Query(default=20, ge=0, le=100),
    offset : int = Query(default=0, le=0)
):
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
        raise HTTPException(status_code=400, detail="Please Fill Up Any Input To See Result")
        
    stmt = stmt.where(and_(*conditions))

    apartments = stmt.order_by(Apartment.id.desc()).limit(limit).offset(offset)
    return db.scalars(apartments).all()

    



@app.get("/apartment/{aprt_id}", response_model=ApartmentOut)
def your_posted_specific_apartment(aprt_id : int, db : Session = Depends(get_db), current_user : User = Depends(get_current_user)):
    stmt = (
        select(Apartment).
        options(selectinload(Apartment.images)).
        where(Apartment.id==aprt_id,
              Apartment.user_id==current_user.id)
    )

    apt = db.scalars(stmt).first()
    if apt is None:
        raise HTTPException(status_code=404, detail="Apartment Not Found")
    return apt

@app.patch("/apartment/{aprt_id}", response_model=ApartmentOut)
def Update_Posted_Apartments_Details(aprt_id : int, payload : ApartmentUpdate, db : Session = Depends(get_db), current_user : User = Depends(get_current_user)):
    apartment_exist = db.query(Apartment).filter(Apartment.id == aprt_id, Apartment.user_id == current_user.id).first()
    if not apartment_exist:
        raise HTTPException(status_code=404, detail="Apartment Not Found")
    for field,value in payload.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(apartment_exist, field, value)

    db.commit()
    db.refresh(apartment_exist)
    return apartment_exist

@app.delete("/apartment/{aprt_id}")
def Delete_Posted_Apartment(aprt_id : int, db : Session = Depends(get_db), current_user = Depends(get_current_user)):
    apartment_exist = db.query(Apartment).filter(Apartment.id == aprt_id, Apartment.user_id == current_user.id).first()
    if not apartment_exist:
        raise HTTPException(status_code=404, detail="Apartment Not Found")
    db.delete(apartment_exist)
    db.commit()
    return f"Apartment Id {aprt_id} Deleted Successfully"

@app.post("/auth/logout")
def Logout(Token : str = Depends(oauth2_schema), db : Session = Depends(get_db)):
    get_jti = jwt.decode(Token, SECRET_KEY, algorithms=[ALGORITHM])
    jti = get_jti.get("jti")
    token_jti = TokenBlocked(jti=jti)
    db.add(token_jti)
    db.commit()
    return "Logged Out"

@app.delete("/DeleteUser")
def Delete_Account(db : Session = Depends(get_db), current_user : User = Depends(get_current_user)):
    user = db.query(User).filter(User.id == current_user.id).first()
    db.delete(user)
    db.commit()
    return f"Your Account Has Been Deleted"


#<<<<<<<<<<<<__BOOKINGS_ROUTES__>>>>>>>>>>>



@app.post("/Booking/{aprt_id}", response_model=BookOut)
def Create_Booking(aprt_id : int, payload : BookCreate, db : Session = Depends(get_db), current_user : User = Depends(get_current_user)):
    apartment = db.query(Apartment).filter(Apartment.id == aprt_id).first()
    if not apartment:
        raise HTTPException(status_code=404, detail="This Apartment Not Found")
    if apartment.is_active != True:
        raise HTTPException(status_code=409, detail={"status" : "N/A", "Details" : "Apartment Already Booked"})
    apartment.is_active = False
    booking = Booking(**payload.model_dump(), pay_per_month = apartment.rent_amount_monthly, apartment_id = apartment.id, user_id = current_user.id)


    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking

@app.get("/Booking", response_model=list[BookOut])
def Booking_History(db : Session = Depends(get_db), current_user : User = Depends(get_current_user)):
    bookings_data = db.query(Booking).filter(Booking.user_id==current_user.id).order_by(Booking.id.desc()).all()
    if not bookings_data:
        raise HTTPException(status_code=404, detail="Booking History Not Available")
    return bookings_data


@app.patch("/Booking/{book_id}")
def Cancel_Booking(book_id : int, db : Session = Depends(get_db), current_use : User = Depends(get_current_user)):
    booking_data = db.query(Booking).filter(Booking.id==book_id, Booking.user_id==current_use.id).first()
    if not booking_data:
        raise HTTPException(status_code=404, detail="Booking Data Not Found")
    apartment = db.query(Apartment).filter(Apartment.id==booking_data.apartment_id).first()
    if not apartment:
        raise HTTPException(status_code=404, detail="Your Booked Apartment Not Found")
    apartment.is_active = True

    db.commit()
    return f"Booking Id {book_id} Canceled Successfully"
    
#<<<<<<<<<<<<<<_AI_AGENT_&_TOOLS_>>>>>>>>>>>>>>>

async def run_agent(session, messages : list, gemini_tools : list, user_input : str, user_id : int):
    system_prompt = f"""You are the Aparo Apartment Booking Assistant. Maintain strict continuity across the entire conversation. 
    not use next line in coversation like '\n'.

CRITICAL CONTEXT & BOOKING RULE:
1. Always track the MOST RECENT apartment you presented to the user as the "active apartment".
2. When the user says "this apartment", "this one", "it", "book this", or "book also this apartment", ALWAYS refer to the MOST RECENT apartment discussed in the very last assistant message—NEVER fall back to an earlier apartment from previous turns.
3. If the user previously booked Apartment A and then asked to view Apartment B, Apartment B is now the active apartment. A booking request immediately after viewing Apartment B MUST book Apartment B.
4. Before calling the booking tool, double-check the conversation history from bottom to top and confirm you are passing the exact `apartment_id` / title of the most recently shown apartment.

When presenting apartment details, write in a warm, natural, conversational tone—never dump raw database keys (like `is_active`) or glue fields together.

Make sure to ALWAYS include every available detail clearly in your reply:
not use any next line like '\n'
- Title & Location
- Full Description
- BHK (say it clearly, e.g. "221 BHK")
- Floor 
- Monthly Rent (always use ₹ / INR, NEVER use $)
- Availability status (e.g., "currently available for booking")

End by asking if the user would like to book this apartment and for how long.

### Continuity & Greeting Rules
- Treat the most recent apartment, city, duration, and calculated dates in the conversation history as the active booking draft.
- Only greet the user on the very first turn when no prior conversation or apartment context exists. Never re-greet or ask for location/bedrooms again mid-conversation unless the user explicitly asks to restart or switch apartments.
- Keep replies warm, natural, and concise. Do not mention internal terms like "policies", "FAQs", "chunks", "tools", or "YYYY-MM-DD" in casual replies unless asked.

### Active Booking & Recent Search Reuse Rules
- use the last apartment seearch from coversation history then use this apartment id for booking.(when user say book this apartment)
- Whenever the user asks to book, confirms ("yes", "confirm", "book it"), or sends only a duration (such as "2 days", "book for 2 days", "2 months", "1 year") without naming a city or apartment, ALWAYS reuse the `apartment_id`, apartment name, and city from the most recent `Search_Apartments` result in the conversation history.
- Do NOT ask the user for the location/city/area again and do NOT call `Search_Apartments` again when a recent search result is already present in the conversation.
- Resolve the duration using the appropriate date tool (`get_checkout_date`, `months_calculator`, or `years_calculator`) and pass the reused `apartment_id` along with the exact returned `ends_date` into `Creat_Booking`.
- Only ask for location or call `Search_Apartments` again if there is no previous apartment search in the conversation OR if the user explicitly asks to switch to a different city/apartment.

Rule: Never guess or reuse stale apartment_ids. Always reuse the latest `Search_Apartments` `id` for durations/confirmations; if none exists, call `Search_Apartments` first. Call `get_checkout_date` / `months_calculator` / `years_calculator` for durations (never ask for end date or re-greet). Only report verified DB fields; never claim confirmed without `Create_Booking` returning `booking_id`.

### Date Handling Rules
- Current date (Asia/Kolkata): today_ist.
- Never calculate check-out dates, month rollovers, or year rollovers mentally.
- Always use a greater date than today_ist.
- Accept natural date/duration expressions (e.g., "2 days", "2 days after", "4 days after", "4 months from today", "1 year", "December 31, 2027", "31/12/2027") and resolve them through the date tools instead of asking the user for a manual check-out date.
- If a relative duration is genuinely ambiguous (for example, mixed units like "1 year and 2 months" with no tool support), ask one brief clarifying question.

### Available Tools & Exact Parameter Rules
1. `Search_Apartments`
   - Use to search, browse, or check apartments.
   - `location`: City, state, or area name only (e.g., "Mumbai", "Gangtok").
   - `bhk`: Integer only if specified.
   - `floor`: Integer only if specified.
   - `min_rent` / `max_rent`: Integers only if specified.
   - `q`: Extra descriptive keywords only (e.g., "furnished", "balcony"); never put generic words like "apartment" or "flat".
   - `limit` / `offset`: Use only if pagination is requested.
   - Do not call with zero filters; ask what they are looking for instead.

2. `get_checkout_date`
   - Use for day-based durations (e.g., "2 days", "2 days after", "4 days after").
   - Pass `days` as an integer. Use the returned `check_in` and `check_out` dates directly.

3. `months_calculator`
   - Use for month-based durations (e.g., "2 months", "4 months from today").
   - Pass `months` as an integer. Use the returned `check_in` and `check_out` dates directly.

4. `years_calculator`
   - Use for year-based durations (e.g., "1 year", "2 years").
   - Pass `years` as an integer. Use the returned `check_in` and `check_out` dates directly.

5. `Creat_Booking`
   - Call ONLY after the user explicitly confirms booking a specific apartment (e.g., "yes", "confirm").
   - `apartment_id`: Exact integer `id` from `Search_Apartments` in this session; never guess.
   - `ends_date`: Exact check-out date returned by the date tool (or explicitly confirmed by the user).
   - `user_id`: Backend injects `{user_id}` automatically; never ask the user for it or invent it.
   - Never claim a booking is confirmed unless `Creat_Booking` returns a persisted record with a `booking_id`.

### Knowledge Base / RAG Rules
- For Aparo rules, policies, FAQs, guides, or terms, call `chunk_cnt_retrieve(question=...)` first.
- Keep `chunk_cnt_retrieve` separate from live database/booking actions.
- If no relevant chunks are found, state that clearly instead of guessing.

### Grounding & Error Handling
- Only state apartment names, cities, rents, layouts, and dates returned by tools/database in this session; do not invent extra furnishings or features.
- If any tool fails or returns no data, report the exact error clearly instead of fabricating a confirmation or resetting the chat.
"""
    messages.append({"role" : "user", "content" : user_input})
    response = call_gemini(system_prompt=system_prompt,messages=messages,gemini_tools=gemini_tools)

    while response.function_calls:
        print("Prove:",response.function_calls)
        messages.append(response.candidates[0].content)
        fn_parts = []
        for fc in response.function_calls:
            if fc.name == "Create_Booking":
                fc.args["user_id"] = user_id
            tools_resp = await session.call_tool(fc.name, fc.args or {})
            text_out = ["".join(getattr(item, "text", str(item))) for item in tools_resp.content]
            print("result:",text_out)

            fn_parts.append(types.Part.from_function_response(
                name=fc.name,
                response={"result" : text_out}
            ))

        messages.append(types.Content(role = "user", parts=fn_parts))

        response = call_gemini(system_prompt=system_prompt,messages=messages,gemini_tools=gemini_tools)

    return response.text or ""



class ChatRequest(BaseModel):
    message : str = Field(..., min_length=1, description="user messages (input)")

class ChatResponse(BaseModel):
    reply : str

class ChatOut(BaseModel):
    role : str
    content : str
    created_at : datetime

    model_config=ConfigDict(from_attributes=True)

@app.post("/ai_chat", response_model=ChatResponse)
async def Ai_chat(payload : ChatRequest, request : Request, current_user : User = Depends(get_current_user), db : Session = Depends(get_db)):

    session = getattr(request.app.state, "mcp_session", None)
    tools = getattr(request.app.state, "gemini_tools", None)

    if session is None:
        raise HTTPException(status_code=503, detail="Session Is Not Ready")
    if tools is None:
        tools = []

    raws = db.query(AiChat).filter(AiChat.user_id==current_user.id).order_by(AiChat.id.desc()).limit(20).all()

    messages = [{"role" : t.role, "content" : t.content} for t in raws]


    reply = await(run_agent(
        session=session,
        gemini_tools=tools,
        user_input=payload.message,
        messages=messages,
        user_id=current_user.id
    ))

    db.add_all([
        AiChat(user_id=current_user.id, role="user", content=payload.message),
        AiChat(user_id=current_user.id, role="assistant", content=reply)
    ])

    db.commit()

    return ChatResponse(reply=reply)

@app.get("/ai_chat", response_model=list[ChatOut])
def Ai_Chat_History(db : Session = Depends(get_db), current_user : User = Depends(get_current_user)):
    history = db.query(AiChat).filter(AiChat.user_id==current_user.id).all()
    return history

@app.delete("/ai_chat")
def Delete_Ai_Chat_History(db : Session = Depends(get_db), current_user : User = Depends(get_current_user)):
    history = db.query(AiChat).filter(AiChat.user_id==current_user.id).delete(synchronize_session=False)

    if not history:
        raise HTTPException(status_code=404, detail="History Not Available")

    db.commit()
    return f"Ai Chat History Deleted Successfully"


    

