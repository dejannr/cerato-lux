from __future__ import annotations

import json
import hashlib
import hmac
import os
import secrets
import shutil
import uuid
import re
import unicodedata
from difflib import SequenceMatcher
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request as URLRequest, urlopen

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse, Response as FastAPIResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, create_engine, inspect, or_, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from PIL import Image, ImageCms, ImageOps
import boto3
from botocore.exceptions import ClientError, BotoCoreError
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from backend.usage_log import record_usage

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent
DB_URL = os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'cerato_lux.db'}")
SPACES_BUCKET = os.getenv("SPACES_BUCKET", "").strip()
SPACES_REGION = os.getenv("SPACES_REGION", "fra1").strip()
SPACES_ACCESS_KEY_ID = os.getenv("SPACES_ACCESS_KEY_ID", "").strip()
SPACES_SECRET_ACCESS_KEY = os.getenv("SPACES_SECRET_ACCESS_KEY", "").strip()
SPACES_ENDPOINT = f"https://{SPACES_REGION}.digitaloceanspaces.com"
spaces = boto3.client("s3", region_name=SPACES_REGION, endpoint_url=SPACES_ENDPOINT,
    aws_access_key_id=SPACES_ACCESS_KEY_ID or None,
    aws_secret_access_key=SPACES_SECRET_ACCESS_KEY or None) if SPACES_ACCESS_KEY_ID and SPACES_SECRET_ACCESS_KEY else None
connect_args = {"check_same_thread": False} if DB_URL.startswith("sqlite") else {}
engine = create_engine(DB_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase): pass

class Site(Base):
    __tablename__ = "sites"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    address: Mapped[str] = mapped_column(String(300))
    city: Mapped[str] = mapped_column(String(120), default="")
    latitude: Mapped[float | None] = mapped_column(nullable=True)
    longitude: Mapped[float | None] = mapped_column(nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    archived_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"))
    report_date: Mapped[date] = mapped_column(Date)
    author: Mapped[str] = mapped_column(String(160), default="Rukovodilac")
    status: Mapped[str] = mapped_column(String(20), default="draft")
    worker_ids: Mapped[str] = mapped_column(Text, default="[]")
    worker_names: Mapped[str] = mapped_column(Text, default="[]")
    worker_count: Mapped[int] = mapped_column(Integer, default=0)
    crew_name: Mapped[str] = mapped_column(String(160), default="")
    vehicle_count: Mapped[int] = mapped_column(Integer, default=0)
    work_description: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    weather: Mapped[str] = mapped_column(String(180), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

class Photo(Base):
    __tablename__ = "photos"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(300))
    caption: Mapped[str] = mapped_column(String(240), default="")

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20), default="operator")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)

class LoginThrottle(Base):
    __tablename__ = "login_throttles"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    window_started: Mapped[datetime] = mapped_column(DateTime)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

class UserSecurity(Base):
    __tablename__ = "user_security"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)

Base.metadata.create_all(engine)

def migrate_site_archive_date():
    """Keep the day a site stopped being active for historical report calendars."""
    columns = {column["name"] for column in inspect(engine).get_columns("sites")}
    if "archived_on" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE sites ADD COLUMN archived_on DATE"))
    # Legacy archived sites have no recorded date. Treat them as active through
    # the date this migration first runs, rather than losing all historical days.
    with engine.begin() as connection:
        connection.execute(text("UPDATE sites SET archived_on = :today WHERE active = false AND archived_on IS NULL"), {"today": date.today()})

migrate_site_archive_date()

def migrate_report_archive():
    columns = {column["name"] for column in inspect(engine).get_columns("reports")}
    if "archived_at" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE reports ADD COLUMN archived_at TIMESTAMP"))

migrate_report_archive()

def migrate_multiple_reports_per_day():
    """Remove the MVP's one-report-per-site/day constraint from existing databases."""
    if engine.dialect.name == "postgresql":
        # Existing preview databases were created with this constraint. Keep this
        # idempotent so deployments and restarts safely converge to the new schema.
        with engine.begin() as connection:
            constraints=inspect(connection).get_unique_constraints("reports")
            for item in constraints:
                if set(item.get("column_names") or []) == {"site_id","report_date"}:
                    quoted=engine.dialect.identifier_preparer.quote(item["name"])
                    connection.execute(text(f"ALTER TABLE reports DROP CONSTRAINT {quoted}"))
    elif engine.dialect.name == "sqlite":
        constraints = inspect(engine).get_unique_constraints("reports")
        if any(set(item.get("column_names") or []) == {"site_id", "report_date"} for item in constraints):
            # SQLite cannot drop a table constraint in place. Rebuild only this
            # table, preserving ids and all report data while photos keep their FK.
            with engine.connect() as connection:
                connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
                connection.commit()
                try:
                    with connection.begin():
                        connection.exec_driver_sql("""CREATE TABLE reports_without_daily_unique (
                            id INTEGER NOT NULL PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites(id),
                            report_date DATE NOT NULL, author VARCHAR(160) NOT NULL, status VARCHAR(20) NOT NULL,
                            worker_ids TEXT NOT NULL, worker_names TEXT NOT NULL, worker_count INTEGER NOT NULL,
                            crew_name VARCHAR(160) NOT NULL, vehicle_count INTEGER NOT NULL,
                            work_description TEXT NOT NULL, notes TEXT NOT NULL, weather VARCHAR(180) NOT NULL,
                            created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)""")
                        connection.exec_driver_sql("INSERT INTO reports_without_daily_unique SELECT * FROM reports")
                        connection.exec_driver_sql("DROP TABLE reports")
                        connection.exec_driver_sql("ALTER TABLE reports_without_daily_unique RENAME TO reports")
                finally:
                    connection.exec_driver_sql("PRAGMA foreign_keys=ON")
                    connection.commit()

migrate_multiple_reports_per_day()
app = FastAPI(title="Luks Elektro — Terenski dnevnik API", version="0.1.0")
ALLOWED_ORIGINS = {"http://127.0.0.1:5173", "http://localhost:5173"}
app.add_middleware(CORSMiddleware, allow_origins=sorted(ALLOWED_ORIGINS), allow_methods=["*"], allow_headers=["*"], allow_credentials=True)

@app.middleware("http")
async def protect_cookie_mutations(request: Request, call_next):
    started = datetime.utcnow()
    usage_user = None
    usage_session_ref = None
    token = request.cookies.get(SESSION_COOKIE)
    if token and request.url.path.startswith("/api/"):
        # This is intentionally metadata-only: no body, query string, address or IP.
        try:
            with SessionLocal() as usage_db:
                auth = usage_db.query(AuthSession).filter_by(token_hash=hashlib.sha256(token.encode()).hexdigest()).first()
                if auth and auth.expires_at > datetime.utcnow():
                    candidate = usage_db.get(User, auth.user_id)
                    if candidate and candidate.active:
                        usage_user = candidate
                        usage_session_ref = hashlib.sha256(token.encode()).hexdigest()
        except Exception:
            pass
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.url.path != "/api/auth/login" and request.cookies.get(SESSION_COOKIE):
        token = request.cookies[SESSION_COOKIE]
        if not hmac.compare_digest(csrf_for(token), request.headers.get("x-csrf-token", "")):
            return JSONResponse(status_code=403, content={"detail": "Bezbednosna provera nije prošla. Osvežite stranicu i pokušajte ponovo."})
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/") and path not in {"/api/health", "/api/usage/events"}:
        route = request.scope.get("route")
        route_name = getattr(route, "path", None) or path
        params = request.scope.get("path_params", {})
        entity_ids = {}
        for source, target in (("rid", "report_id"), ("sid", "site_id"), ("photo_id", "photo_id")):
            value = params.get(source)
            if isinstance(value, int) and value > 0:
                entity_ids[target] = value
        record_usage("api_request", user=usage_user, session_ref=usage_session_ref,
                     method=request.method, route=route_name, status=response.status_code,
                     duration_ms=max(0, int((datetime.utcnow() - started).total_seconds() * 1000)),
                     **entity_ids)
    return response

def db():
    session = SessionLocal()
    try: yield session
    finally: session.close()

ROLES = {"admin", "operator", "director"}
SESSION_COOKIE = "cerato_session"
password_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, hash_len=32, salt_len=16, type=Type.ID)
def password_hash(password: str) -> str:
    return password_hasher.hash(password)

def verify_password(password: str, encoded: str) -> bool:
    try:
        if encoded.startswith("$argon2id$"):
            password_hasher.verify(encoded, password)
            return True
        scheme, salt_hex, digest_hex = encoded.split("$", 2)
        if scheme != "scrypt": return False
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError, InvalidHashError, VerifyMismatchError): return False

def csrf_for(token: str) -> str:
    return hmac.new(token.encode(), b"cerato-lux-csrf-v1", hashlib.sha256).hexdigest()

LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_LOCK = timedelta(minutes=15)
def throttle_key(scope: str) -> str:
    return hashlib.sha256(scope.encode()).hexdigest()

def throttle_state(session: Session, keys: list[str], now: datetime) -> bool:
    rows = session.query(LoginThrottle).filter(LoginThrottle.key.in_(keys)).all()
    return any(row.locked_until and row.locked_until > now for row in rows)

def record_login_failure(session: Session, keys: list[str], now: datetime):
    # Row locks prevent parallel requests from losing failure increments on PostgreSQL.
    rows = {row.key: row for row in session.query(LoginThrottle).filter(LoginThrottle.key.in_(keys)).with_for_update().all()}
    limits = {keys[0]: 5, keys[1]: 30}
    for key in keys:
        row = rows.get(key)
        if row is None:
            row = LoginThrottle(key=key, failures=0, window_started=now)
            session.add(row)
        if row.window_started + LOGIN_WINDOW <= now:
            row.failures = 0
            row.window_started = now
            row.locked_until = None
        row.failures += 1
        if row.failures >= limits[key]:
            row.locked_until = now + LOGIN_LOCK
    session.commit()

def user_json(user: User):
    return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role, "active": user.active, "created_at": user.created_at.isoformat()}

def current_user(request: Request, session: Session = Depends(db)) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token: raise HTTPException(401, "Prijavite se da biste nastavili.")
    auth = session.query(AuthSession).filter_by(token_hash=hashlib.sha256(token.encode()).hexdigest()).first()
    if not auth or auth.expires_at <= datetime.utcnow(): raise HTTPException(401, "Sesija je istekla. Prijavite se ponovo.")
    user = session.get(User, auth.user_id)
    if not user or not user.active: raise HTTPException(401, "Korisnički nalog nije aktivan.")
    return user

def session_usage_ref(request: Request) -> str | None:
    token = request.cookies.get(SESSION_COOKIE)
    return hashlib.sha256(token.encode()).hexdigest() if token else None

def password_change_required(session: Session, user: User) -> bool:
    security = session.get(UserSecurity, user.id)
    return bool(security and security.must_change_password)

def require_csrf(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    supplied = request.headers.get("x-csrf-token", "")
    if not token or not hmac.compare_digest(csrf_for(token), supplied):
        raise HTTPException(403, "Bezbednosna provera nije prošla. Osvežite stranicu i pokušajte ponovo.")

def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin": raise HTTPException(403, "Ovu radnju može da izvrši samo administrator.")
    return user

def require_editor(user: User = Depends(current_user)) -> User:
    if user.role not in ("admin", "operator"): raise HTTPException(403, "Nemate dozvolu za izmenu podataka.")
    return user

@app.get("/uploads/{filename:path}")
def get_upload(filename: str, user: User = Depends(current_user)):
    if not filename or filename.startswith("/") or ".." in filename.split("/"):
        raise HTTPException(404,"Fotografija nije pronađena.")
    if not spaces or not SPACES_BUCKET:
        raise HTTPException(503,"Skladište fotografija trenutno nije dostupno.")
    try:
        result=spaces.get_object(Bucket=SPACES_BUCKET,Key=filename)
        return FastAPIResponse(content=result["Body"].read(),media_type=result.get("ContentType","image/jpeg"),headers={"Cache-Control":"private, max-age=300","X-Content-Type-Options":"nosniff"})
    except ClientError as error:
        code=error.response.get("Error",{}).get("Code")
        if code in ("NoSuchKey","404","NotFound"):
            raise HTTPException(404,"Fotografija nije pronađena.")
        raise HTTPException(502,"Fotografija trenutno nije dostupna.")
    except BotoCoreError:
        raise HTTPException(502,"Fotografija trenutno nije dostupna.")

class SiteIn(BaseModel): name: str; address: str; city: str = ""; latitude: float | None = None; longitude: float | None = None
class ReportIn(BaseModel):
    site_id: int
    report_date: date = Field(default_factory=date.today)
    author: str = "Rukovodilac"
    status: str = "draft"
    worker_count: int = Field(default=0, ge=0)
    vehicle_count: int = Field(default=0, ge=0)
    work_description: str = ""
    notes: str = ""
    weather: str = ""

class LoginIn(BaseModel): username: str = Field(min_length=1, max_length=80); password: str = Field(min_length=1, max_length=1024)
class UsageEventIn(BaseModel):
    event: str
    screen: str | None = None
    modal: str | None = None
    active_seconds: int | None = Field(default=None, ge=0, le=120)
    site_id: int | None = Field(default=None, gt=0)
    report_id: int | None = Field(default=None, gt=0)
    report_ids: list[int] | None = Field(default=None, max_length=500)

USAGE_SCREENS = {"launcher", "home", "reports", "sites", "site-detail", "users"}
USAGE_MODALS = {"", "report", "detail", "site", "site-edit", "password"}

class PasswordChangeIn(BaseModel): current_password: str = Field(min_length=1, max_length=1024); new_password: str = Field(min_length=1, max_length=1024)
class UserIn(BaseModel):
    username: str
    full_name: str
    password: str = Field(min_length=1, max_length=1024)
    role: str

def site_json(s: Site, dbs: Session):
    latest = dbs.query(Report).filter_by(site_id=s.id).order_by(Report.report_date.desc()).first()
    return {"id":s.id,"name":s.name,"address":s.address,"city":s.city,"latitude":s.latitude,"longitude":s.longitude,"active":s.active,"latest_report_date":latest.report_date.isoformat() if latest else None}
def report_json(r: Report, dbs: Session):
    s = dbs.get(Site, r.site_id)
    photos = dbs.query(Photo).filter_by(report_id=r.id).all()
    return {"id":r.id,"site_id":r.site_id,"site_name":s.name if s else "","site_address":s.address if s else "","report_date":r.report_date.isoformat(),"author":r.author,"status":r.status,"worker_count":r.worker_count,"vehicle_count":r.vehicle_count,"work_description":r.work_description,"notes":r.notes,"weather":r.weather,"created_at":r.created_at.isoformat(),"updated_at":r.updated_at.isoformat(),"archived_at":r.archived_at.isoformat() if r.archived_at else None,"photos":[{"id":p.id,"url":f"/uploads/{p.filename}","caption":p.caption} for p in photos]}

def normalize_uploaded_photo(source_bytes: bytes | Path, target_path: Path | None = None) -> bytes | None:
    """Apply orientation and normalize color/alpha, entirely in memory."""
    import io
    output=io.BytesIO()
    source=io.BytesIO(source_bytes) if isinstance(source_bytes,bytes) else source_bytes
    with Image.open(source) as original:
        image = ImageOps.exif_transpose(original)
        image.thumbnail((2000, 2000))
        if image.mode in ("RGBA","LA") or "transparency" in image.info:
            rgba=image.convert("RGBA")
            background=Image.new("RGBA",rgba.size,(255,255,255,255))
            image=Image.alpha_composite(background,rgba).convert("RGB")
        elif image.info.get("icc_profile"):
            try: image=ImageCms.profileToProfile(image,io.BytesIO(image.info["icc_profile"]),ImageCms.createProfile("sRGB"),outputMode="RGB")
            except (OSError,ValueError): image=image.convert("RGB")
        else: image=image.convert("RGB")
        image.save(output, "JPEG", quality=84, optimize=True)
    result=output.getvalue()
    if target_path is not None:
        target_path.write_bytes(result)
        return None
    return result
def save_report(data: ReportIn, dbs: Session, existing: Report | None = None, author: str | None = None):
    if data.status not in ("draft", "sent"): raise HTTPException(422,"Neispravan status.")
    site = dbs.get(Site, data.site_id)
    if not site: raise HTTPException(404,"Gradilište nije pronađeno.")
    r = existing or Report(site_id=data.site_id, report_date=data.report_date)
    if existing:
        existing.site_id=data.site_id
        existing.report_date=data.report_date
    r.author=author or data.author; r.status=data.status
    # Retain legacy columns for compatibility with databases created by the first MVP revision.
    r.worker_ids="[]"; r.worker_names="[]"; r.crew_name=""
    r.worker_count=data.worker_count
    r.vehicle_count=data.vehicle_count; r.work_description=data.work_description; r.notes=data.notes; r.weather=data.weather
    dbs.add(r); dbs.commit(); dbs.refresh(r); return r

@app.get("/api/health")
def health(): return {"ok":True,"app":"Luks Elektro — Terenski dnevnik"}

@app.post("/api/auth/login")
def login(data: LoginIn, response: Response, request: Request, session: Session = Depends(db)):
    origin = request.headers.get("origin")
    expected_origin = f"{request.url.scheme}://{request.url.netloc}"
    if origin and origin.rstrip("/") != expected_origin and origin.rstrip("/") not in ALLOWED_ORIGINS:
        raise HTTPException(403, "Poreklo zahteva nije dozvoljeno.")
    normalized_username = data.username.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    keys = [throttle_key(f"account\0{client_ip}\0{normalized_username}"), throttle_key(f"ip\0{client_ip}")]
    now = datetime.utcnow()
    session.query(LoginThrottle).filter(LoginThrottle.window_started < now - timedelta(days=1)).delete(synchronize_session=False)
    if throttle_state(session, keys, now):
        raise HTTPException(429, "Previše neuspešnih pokušaja prijave. Sačekajte 15 minuta pa pokušajte ponovo.")
    user = session.query(User).filter_by(username=normalized_username).first()
    if not user or not user.active or not verify_password(data.password, user.password_hash):
        record_login_failure(session, keys, now)
        raise HTTPException(401, "Korisničko ime ili lozinka nisu ispravni.")
    security = session.get(UserSecurity, user.id)
    if security is None:
        security = UserSecurity(user_id=user.id, must_change_password=False)
        session.add(security)
    security.must_change_password = False
    session.query(LoginThrottle).filter(LoginThrottle.key.in_(keys)).delete(synchronize_session=False)
    token = secrets.token_urlsafe(32)
    session.query(AuthSession).filter(AuthSession.expires_at <= datetime.utcnow()).delete(synchronize_session=False)
    session.add(AuthSession(user_id=user.id, token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=datetime.utcnow()+timedelta(days=14)))
    session.commit()
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
    response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=request.url.scheme == "https" or forwarded_proto == "https", samesite="lax", max_age=14*24*60*60, path="/")
    if user.password_hash.startswith("scrypt$") or password_hasher.check_needs_rehash(user.password_hash):
        user.password_hash = password_hash(data.password)
        session.commit()
    session.refresh(security)
    record_usage("session_start", user=user, session_ref=hashlib.sha256(token.encode()).hexdigest())
    return {"user": user_json(user), "csrf_token": csrf_for(token), "must_change_password": security.must_change_password}

@app.post("/api/auth/logout", dependencies=[Depends(require_csrf)])
def logout(request: Request, response: Response, session: Session = Depends(db), user: User = Depends(current_user)):
    token=request.cookies.get(SESSION_COOKIE)
    record_usage("session_end", user=user, session_ref=session_usage_ref(request), reason="logout")
    if token:
        session.query(AuthSession).filter_by(token_hash=hashlib.sha256(token.encode()).hexdigest()).delete()
        session.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}

@app.post("/api/usage/events")
def usage_event(data: UsageEventIn, request: Request, user: User = Depends(current_user)):
    if data.event not in {"screen_view", "heartbeat", "session_ready", "page_leave", "pdf_export"}:
        raise HTTPException(422, "Nepoznat događaj korišćenja.")
    if data.screen is not None and data.screen not in USAGE_SCREENS:
        raise HTTPException(422, "Nepoznat ekran.")
    if data.modal is not None and data.modal not in USAGE_MODALS:
        raise HTTPException(422, "Nepoznat dijalog.")
    details = {"screen": data.screen, "modal": data.modal, "site_id": data.site_id, "report_id": data.report_id,
               "report_ids": [item for item in (data.report_ids or []) if item > 0] or None}
    if data.event == "heartbeat":
        details["active_seconds"] = min(data.active_seconds or 60, 60)
    details = {key: value for key, value in details.items() if value is not None}
    record_usage(data.event, user=user, session_ref=session_usage_ref(request), **details)
    return {"ok": True}

@app.get("/api/auth/me")
def auth_me(request: Request, user: User = Depends(current_user), session: Session = Depends(db)):
    token = request.cookies.get(SESSION_COOKIE, "")
    return {"user": user_json(user), "csrf_token": csrf_for(token), "must_change_password": password_change_required(session, user)}

@app.post("/api/auth/change-password")
def change_password(data: PasswordChangeIn, response: Response, request: Request, user: User = Depends(current_user), session: Session = Depends(db)):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Trenutna lozinka nije ispravna.")
    if verify_password(data.new_password, user.password_hash):
        raise HTTPException(422, "Nova lozinka mora biti drugačija od trenutne.")
    user.password_hash = password_hash(data.new_password)
    security = session.get(UserSecurity, user.id)
    if security: security.must_change_password = False
    # Rotate the current session and revoke every other device/session.
    session.query(AuthSession).filter_by(user_id=user.id).delete(synchronize_session=False)
    token = secrets.token_urlsafe(32)
    session.add(AuthSession(user_id=user.id, token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=datetime.utcnow()+timedelta(days=14)))
    session.commit()
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
    response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=request.url.scheme == "https" or forwarded_proto == "https", samesite="lax", max_age=14*24*60*60, path="/")
    return {"ok": True, "csrf_token": csrf_for(token), "must_change_password": False}

class UserUpdate(BaseModel):
    full_name: str
    role: str
    active: bool = True
    password: str | None = Field(default=None, min_length=1, max_length=1024)

@app.get("/api/admin/users")
def list_users(session: Session = Depends(db), admin: User = Depends(require_admin)):
    return [user_json(u) for u in session.query(User).order_by(User.created_at, User.username).all()]

@app.post("/api/admin/users")
def create_user(data: UserIn, session: Session = Depends(db), admin: User = Depends(require_admin)):
    username=data.username.strip().lower()
    if not username or len(username)>80 or any(c.isspace() for c in username): raise HTTPException(422,"Korisničko ime mora biti bez razmaka i do 80 znakova.")
    if data.role not in ROLES: raise HTTPException(422,"Izabrana uloga nije ispravna.")
    if not data.full_name.strip(): raise HTTPException(422,"Ime i prezime su obavezni.")
    if session.query(User).filter_by(username=username).first(): raise HTTPException(409,"Korisničko ime je već zauzeto.")
    user=User(username=username, full_name=data.full_name.strip(), password_hash=password_hash(data.password), role=data.role, active=True)
    session.add(user); session.commit(); session.refresh(user)
    return user_json(user)

@app.put("/api/admin/users/{user_id}")
def update_user(user_id: int, data: UserUpdate, session: Session = Depends(db), admin: User = Depends(require_admin)):
    user=session.get(User,user_id)
    if not user: raise HTTPException(404,"Korisnik nije pronađen.")
    if data.role not in ROLES: raise HTTPException(422,"Izabrana uloga nije ispravna.")
    if not data.full_name.strip(): raise HTTPException(422,"Ime i prezime su obavezni.")
    if user.role == "admin" and user.active and (not data.active or data.role != "admin"):
        remaining=session.query(User).filter(User.role=="admin",User.active.is_(True),User.id!=user.id).count()
        if remaining == 0: raise HTTPException(409,"U sistemu mora ostati najmanje jedan aktivan administrator.")
    password_changed=bool(data.password)
    user.full_name=data.full_name.strip(); user.role=data.role; user.active=data.active
    if password_changed: user.password_hash=password_hash(data.password)
    session.commit(); session.refresh(user)
    if not user.active or user.role != "admin" or password_changed:
        session.query(AuthSession).filter_by(user_id=user.id).delete(); session.commit()
    return user_json(user)

@app.get("/api/sites")
def list_sites(db: Session=Depends(db), user: User=Depends(current_user)): return [site_json(s,db) for s in db.query(Site).order_by(Site.active.desc(),Site.name).all()]
@app.post("/api/sites")
def create_site(data: SiteIn, request: Request, db: Session=Depends(db), user: User=Depends(require_editor)):
    s=Site(**data.model_dump()); db.add(s); db.commit(); db.refresh(s)
    record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="site_created", site_id=s.id)
    return site_json(s,db)
@app.put("/api/sites/{sid}")
def update_site(sid:int,data:SiteIn,request:Request,db:Session=Depends(db),user:User=Depends(require_editor)):
    s=db.get(Site,sid)
    if not s: raise HTTPException(404,"Gradilište nije pronađeno.")
    for k,v in data.model_dump().items(): setattr(s,k,v)
    db.commit(); record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="site_updated", site_id=s.id); return site_json(s,db)
@app.delete("/api/sites/{sid}")
def archive_site(sid:int,request:Request,db:Session=Depends(db),user:User=Depends(require_editor)):
    s=db.get(Site,sid)
    if not s: raise HTTPException(404,"Gradilište nije pronađeno.")
    s.active=False; s.archived_on=date.today(); db.commit(); record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="site_archived", site_id=s.id); return {"ok":True}

@app.post("/api/sites/{sid}/restore")
def restore_site(sid:int,request:Request,db:Session=Depends(db),user:User=Depends(require_editor)):
    s=db.get(Site,sid)
    if not s: raise HTTPException(404,"Gradilište nije pronađeno.")
    s.active=True; s.archived_on=None; db.commit()
    record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="site_restored", site_id=s.id)
    return {"ok":True}

@app.get("/api/reports")
def list_reports(q:str="",site_ids:str="",status:str="",from_date:date|None=None,to_date:date|None=None,with_photos:bool=False,sort:str="newest",include_archived:bool=False,db:Session=Depends(db),user:User=Depends(current_user)):
    query=db.query(Report)
    if not include_archived: query=query.filter(Report.archived_at.is_(None))
    if q: query=query.filter(or_(Report.work_description.ilike(f"%{q}%"),Report.notes.ilike(f"%{q}%"),Report.author.ilike(f"%{q}%")))
    ids=[int(x) for x in site_ids.split(",") if x.strip().isdigit()]
    if ids: query=query.filter(Report.site_id.in_(ids))
    if status in ("draft","sent"): query=query.filter(Report.status==status)
    if from_date: query=query.filter(Report.report_date>=from_date)
    if to_date: query=query.filter(Report.report_date<=to_date)
    if sort == "updated":
        order = (Report.updated_at.desc(), Report.report_date.desc(), Report.id.desc())
    elif sort == "oldest":
        order = (Report.report_date.asc(), Report.created_at.asc(), Report.id.asc())
    else:
        # Newest work date first; when several reports share a date, the most
        # recently created one must still appear first (e.g. after publishing).
        order = (Report.report_date.desc(), Report.created_at.desc(), Report.id.desc())
    rows=query.order_by(*order).all()
    if with_photos: rows=[r for r in rows if db.query(Photo.id).filter_by(report_id=r.id).first()]
    return [report_json(r,db) for r in rows]

@app.get("/api/report-calendar")
def report_calendar(month: str = Query(pattern=r"^\d{4}-\d{2}$"), db: Session=Depends(db), user: User=Depends(current_user)):
    """Return site/report status by report_date for one month (all sites, all roles)."""
    try:
        year, month_number = (int(part) for part in month.split("-"))
        first = date(year, month_number, 1)
    except (ValueError, TypeError):
        raise HTTPException(422, "Mesec kalendara nije ispravan.")
    current_month = date.today().replace(day=1)
    if first > current_month:
        raise HTTPException(422, "Budući meseci nisu dostupni.")
    next_month = date(year + (month_number == 12), 1 if month_number == 12 else month_number + 1, 1)
    last = next_month - timedelta(days=1)
    sites = db.query(Site).filter(Site.created_at < datetime.combine(next_month, time.min)).filter(
        (Site.archived_on.is_(None)) | (Site.archived_on >= first)
    ).order_by(Site.name, Site.id).all()
    reports = db.query(Report).filter(Report.status == "sent", Report.report_date >= first, Report.report_date <= last).all()
    sent_by_day: dict[date, set[int]] = {}
    for report in reports:
        sent_by_day.setdefault(report.report_date, set()).add(report.site_id)
    days = {}
    today_date = date.today()
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        if day > today_date:
            continue
        active = [site for site in sites
                  if site.created_at.date() <= day and (site.archived_on is None or day < site.archived_on)]
        sent_ids = sent_by_day.get(day, set())
        rows = [{"site_id": site.id, "site_name": site.name, "sent": site.id in sent_ids} for site in active]
        days[day.isoformat()] = {"sent": sum(1 for site in active if site.id in sent_ids), "total": len(active), "sites": rows}
    return {"month": first.isoformat()[:7], "days": days}
@app.get("/api/reports/{rid}")
def get_report(rid:int,request:Request,db:Session=Depends(db),user:User=Depends(current_user)):
    r=db.get(Report,rid)
    if not r: raise HTTPException(404,"Izveštaj nije pronađen.")
    record_usage("report_opened", user=user, session_ref=session_usage_ref(request), report_id=r.id, site_id=r.site_id)
    return report_json(r,db)
@app.post("/api/reports")
def create_report(data:ReportIn,request:Request,db:Session=Depends(db),user:User=Depends(require_editor)):
    r=save_report(data,db,author=user.full_name)
    record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="report_created", report_id=r.id, site_id=r.site_id, report_status=r.status)
    return report_json(r,db)
@app.put("/api/reports/{rid}")
def update_report(rid:int,data:ReportIn,request:Request,db:Session=Depends(db),user:User=Depends(require_editor)):
    r=db.get(Report,rid)
    if not r: raise HTTPException(404,"Izveštaj nije pronađen.")
    r=save_report(data,db,r,author=user.full_name)
    record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="report_updated", report_id=r.id, site_id=r.site_id, report_status=r.status)
    return report_json(r,db)
@app.post("/api/reports/{rid}/archive")
def archive_report(rid:int,request:Request,db:Session=Depends(db),user:User=Depends(require_editor)):
    r=db.get(Report,rid)
    if not r: raise HTTPException(404,"Izveštaj nije pronađen.")
    if r.archived_at is None: r.archived_at=datetime.utcnow(); db.commit()
    record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="report_archived", report_id=r.id, site_id=r.site_id)
    return {"ok":True}

@app.post("/api/reports/{rid}/restore")
def restore_report(rid:int,request:Request,db:Session=Depends(db),user:User=Depends(require_editor)):
    r=db.get(Report,rid)
    if not r: raise HTTPException(404,"Izveštaj nije pronađen.")
    r.archived_at=None; db.commit()
    record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="report_restored", report_id=r.id, site_id=r.site_id)
    return {"ok":True}

@app.delete("/api/reports/{rid}")
def delete_report(rid:int,request:Request,db:Session=Depends(db),user:User=Depends(require_admin)):
    r=db.get(Report,rid)
    if not r: raise HTTPException(404,"Izveštaj nije pronađen.")
    site_id=r.site_id
    for p in db.query(Photo).filter_by(report_id=rid):
        if spaces and SPACES_BUCKET:
            try: spaces.delete_object(Bucket=SPACES_BUCKET,Key=p.filename)
            except BotoCoreError: raise HTTPException(502,"Fotografija nije mogla da se obriše iz skladišta.")
        db.delete(p)
    db.delete(r); db.commit(); record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="report_deleted", report_id=rid, site_id=site_id); return {"ok":True}
@app.post("/api/reports/{rid}/photos")
async def add_photo(rid:int,request:Request,file:UploadFile=File(...),caption:str=Form(default=""),db:Session=Depends(db),user:User=Depends(require_editor)):
    report=db.get(Report,rid)
    if not report: raise HTTPException(404,"Izveštaj nije pronađen.")
    if not spaces or not SPACES_BUCKET: raise HTTPException(503,"Skladište fotografija trenutno nije dostupno.")
    if file.content_type not in ("image/jpeg","image/png","image/webp"): raise HTTPException(415,"Podržani formati su JPG, PNG i WebP.")
    raw=await file.read()
    if len(raw)>12*1024*1024: raise HTTPException(413,"Fotografija može imati najviše 12 MB.")
    try: optimized=normalize_uploaded_photo(raw)
    except Exception: raise HTTPException(415,"Fajl nije ispravna fotografija.")
    key=f"luks_elektro/terenski_dnevnik/reports/{rid}/{uuid.uuid4().hex}.jpg"
    try:
        spaces.put_object(Bucket=SPACES_BUCKET,Key=key,Body=optimized,ContentType="image/jpeg",CacheControl="private, max-age=300")
    except (BotoCoreError,ClientError):
        raise HTTPException(502,"Fotografija nije mogla da se sačuva. Pokušajte ponovo.")
    p=Photo(report_id=rid,filename=key,caption=caption.strip()[:240]); db.add(p)
    try: db.commit(); db.refresh(p)
    except Exception:
        db.rollback()
        try: spaces.delete_object(Bucket=SPACES_BUCKET,Key=key)
        except BotoCoreError: pass
        raise
    record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="report_photo_added", report_id=rid, site_id=report.site_id, photo_id=p.id)
    return {"id":p.id,"url":f"/uploads/{p.filename}","caption":p.caption}

@app.patch("/api/photos/{photo_id}")
def update_photo_caption(photo_id:int,payload:dict,request:Request,db:Session=Depends(db),user:User=Depends(require_editor)):
    photo=db.get(Photo,photo_id)
    if not photo: raise HTTPException(404,"Fotografija nije pronađena.")
    caption=payload.get("caption","")
    if not isinstance(caption,str): raise HTTPException(422,"Opis fotografije nije ispravan.")
    photo.caption=caption.strip()[:240]
    db.commit()
    report=db.get(Report, photo.report_id)
    record_usage("business_action", user=user, session_ref=session_usage_ref(request), action="photo_caption_updated", report_id=photo.report_id, site_id=report.site_id if report else None, photo_id=photo.id)
    return {"id":photo.id,"caption":photo.caption}

@app.get("/api/weather")
def weather(site_id:int,report_date:date=Query(default_factory=date.today),db:Session=Depends(db),user:User=Depends(current_user)):
    s=db.get(Site,site_id)
    if not s: raise HTTPException(404,"Gradilište nije pronađeno.")
    if report_date < date.today(): raise HTTPException(422,"Prognoza nije dostupna za prošli datum. Unesite vremenske uslove ručno.")
    lat,lon=s.latitude,s.longitude
    try:
        if lat is None or lon is None:
            params=urlencode({"name":f"{s.address}, {s.city}, Serbia","count":1,"language":"sr","format":"json"})
            with urlopen(f"https://geocoding-api.open-meteo.com/v1/search?{params}",timeout=6) as response: locations=json.load(response).get("results",[])
            if not locations: raise HTTPException(422,"Adresa nije pronađena. Dopunite grad ili unesite koordinate u profilu gradilišta.")
            lat,lon=locations[0]["latitude"],locations[0]["longitude"]
            s.latitude,s.longitude=lat,lon; db.commit()
        params=urlencode({"latitude":lat,"longitude":lon,"daily":"weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,wind_speed_10m_max","forecast_days":16,"timezone":"Europe/Belgrade"})
        with urlopen(f"https://api.open-meteo.com/v1/forecast?{params}",timeout=8) as response: data=json.load(response)
        daily=data.get("daily",{}); index=daily.get("time",[]).index(report_date.isoformat())
        return {"date":report_date.isoformat(),"temperature_min":daily["temperature_2m_min"][index],"temperature_max":daily["temperature_2m_max"][index],"precipitation_probability":daily["precipitation_probability_max"][index],"precipitation_sum":daily["precipitation_sum"][index],"wind_speed_max":daily["wind_speed_10m_max"][index],"description":weather_text(daily["weather_code"][index]),"source":"Open-Meteo","latitude":lat,"longitude":lon}
    except HTTPException: raise
    except Exception as exc: raise HTTPException(502,"Prognoza trenutno nije dostupna. Možete nastaviti bez nje.") from exc

@app.get("/api/geocode")
def geocode(q: str = Query(min_length=3, max_length=160), city: str = Query(min_length=2, max_length=100), lat: float | None = None, lon: float | None = None, user: User = Depends(current_user)):
    """Street suggestions constrained to a selected city, backed by Photon/OSM."""
    try:
        city_query = city
        params = urlencode({"street": q, "city": city, "countrycode": "RS", "limit": 12, "lat": lat if lat is not None else 44.8, "lon": lon if lon is not None else 20.46, "zoom": 13, "location_bias_scale": 0.0})
        req = URLRequest(f"https://photon.komoot.io/structured?{params}", headers={"User-Agent": "LuksElektroTerenskiDnevnik/1.0"})
        with urlopen(req, timeout=5) as response:
            features = json.load(response).get("features", [])
        normalize = _geocode_normalize
        query_words = normalize(q).split()
        query_city = normalize(city_query)
        def collect(items):
            found = []
            for feature in items:
                props = feature.get("properties") or {}
                coordinates = (feature.get("geometry") or {}).get("coordinates") or []
                if len(coordinates) < 2 or props.get("countrycode", "").lower() != "rs":
                    continue
                name = props.get("name") or ""
                street = (name if props.get("type") == "street" else props.get("street") or name) or props.get("locality") or ""
                house = props.get("housenumber")
                address = f"{street} {house}".strip() if house and house not in street else street
                result_city = props.get("city") or props.get("district") or props.get("county") or props.get("state") or ""
                result_city_fields = " ".join(str(props.get(key) or "") for key in ("city", "district", "county", "state"))
                if query_city not in normalize(result_city_fields):
                    continue
                result_words = normalize(address).split()
                if not query_words or not result_words:
                    continue
                first_query, first_result = query_words[0], result_words[0]
                if not (first_result.startswith(first_query) or SequenceMatcher(None, first_query, first_result).ratio() >= 0.72):
                    continue
                label = ", ".join(part for part in (address, props.get("postcode"), result_city) if part)
                if not address or not result_city or not label:
                    continue
                address = _serbian_latin(address)
                result_city = _serbian_latin(result_city)
                label = _serbian_latin(label)
                found.append({"label": label, "address": address, "city": result_city, "latitude": coordinates[1], "longitude": coordinates[0]})
            return found
        results = collect(features)
        if not results:
            params = urlencode({"q": q, "countrycode": "RS", "limit": 30, "lat": lat if lat is not None else 44.8, "lon": lon if lon is not None else 20.46, "zoom": 13, "location_bias_scale": 0.0, "layer": "street"})
            req = URLRequest(f"https://photon.komoot.io/api/?{params}", headers={"User-Agent": "LuksElektroTerenskiDnevnik/1.0"})
            with urlopen(req, timeout=5) as response:
                features = json.load(response).get("features", [])
            results = collect(features)
            if lat is not None and lon is not None:
                results.sort(key=lambda item: (item["latitude"] - lat) ** 2 + (item["longitude"] - lon) ** 2)
        return {"results": results}
    except Exception as exc:
        raise HTTPException(502, "Pretraga adresa trenutno nije dostupna. Pokušajte ponovo.") from exc

@app.get("/api/geocode/cities")
def geocode_cities(q: str = Query(min_length=2, max_length=100), user: User = Depends(current_user)):
    try:
        params = urlencode({"name": q, "count": 8, "language": "sr", "countryCode": "RS"})
        with urlopen(f"https://geocoding-api.open-meteo.com/v1/search?{params}", timeout=5) as response:
            items = json.load(response).get("results", [])
        return {"results": [{"name": item["name"], "admin1": item.get("admin1", ""), "admin2": item.get("admin2", ""), "latitude": item["latitude"], "longitude": item["longitude"]} for item in items if item.get("country_code") == "RS"]}
    except Exception as exc:
        raise HTTPException(502, "Pretraga gradova trenutno nije dostupna. Pokušajte ponovo.") from exc

def _geocode_normalize(value: str) -> str:
    cyrillic_to_latin = str.maketrans({"а":"a","б":"b","в":"v","г":"g","д":"d","ђ":"đ","е":"e","ж":"ž","з":"z","и":"i","ј":"j","к":"k","л":"l","м":"m","н":"n","о":"o","п":"p","р":"r","с":"s","т":"t","ћ":"ć","у":"u","ф":"f","х":"h","ц":"c","ч":"č","ш":"š","љ":"lj","њ":"nj","џ":"dž"})
    text = value.lower().translate(cyrillic_to_latin)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()

def _serbian_latin(value: str) -> str:
    for source, target in (("Љ", "Lj"), ("Њ", "Nj"), ("Џ", "Dž"), ("љ", "lj"), ("њ", "nj"), ("џ", "dž")):
        value = value.replace(source, target)
    return value.translate(str.maketrans({"А":"A","Б":"B","В":"V","Г":"G","Д":"D","Ђ":"Đ","Е":"E","Ж":"Ž","З":"Z","И":"I","Ј":"J","К":"K","Л":"L","М":"M","Н":"N","О":"O","П":"P","Р":"R","С":"S","Т":"T","Ћ":"Ć","У":"U","Ф":"F","Х":"H","Ц":"C","Ч":"Č","Ш":"Š","а":"a","б":"b","в":"v","г":"g","д":"d","ђ":"đ","е":"e","ж":"ž","з":"z","и":"i","ј":"j","к":"k","л":"l","м":"m","н":"n","о":"o","п":"p","р":"r","с":"s","т":"t","ћ":"ć","у":"u","ф":"f","х":"h","ц":"c","ч":"č","ш":"š"}))

def weather_text(code):
    return {0:"Vedro",1:"Pretežno vedro",2:"Delimično oblačno",3:"Oblačno",45:"Magla",48:"Magla",51:"Slaba rosulja",53:"Rosulja",55:"Jaka rosulja",61:"Slaba kiša",63:"Kiša",65:"Jaka kiša",71:"Slab sneg",73:"Sneg",75:"Jak sneg",80:"Pljuskovi",81:"Pljuskovi",82:"Jaki pljuskovi",95:"Grmljavina",96:"Grmljavina",99:"Grmljavina"}.get(code,"Promenljivo")

@app.get("/api/summary")
def summary(db:Session=Depends(db),user:User=Depends(current_user)):
    sites=db.query(Site).filter_by(active=True).all(); reports=db.query(Report).all(); today=date.today()
    return {"site_count":len(sites),"today_reports":sum(r.report_date==today for r in reports),"draft_count":sum(r.status=="draft" for r in reports),"report_count":len(reports)}
