from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, or_
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from PIL import Image

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent
DB_URL = os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'cerato_lux.db'}")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(ROOT / "backend/uploads")))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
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
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class Worker(Base):
    __tablename__ = "workers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(120), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)

class Crew(Base):
    __tablename__ = "crews"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))

class CrewWorker(Base):
    __tablename__ = "crew_workers"
    id: Mapped[int] = mapped_column(primary_key=True)
    crew_id: Mapped[int] = mapped_column(ForeignKey("crews.id", ondelete="CASCADE"))
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"))

class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("site_id", "report_date", name="uq_report_site_date"),)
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

class Photo(Base):
    __tablename__ = "photos"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(300))
    caption: Mapped[str] = mapped_column(String(240), default="")

Base.metadata.create_all(engine)
app = FastAPI(title="Cerato Lux API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")

def db():
    session = SessionLocal()
    try: yield session
    finally: session.close()

class SiteIn(BaseModel): name: str; address: str; city: str = ""; latitude: float | None = None; longitude: float | None = None
class WorkerIn(BaseModel): name: str; role: str = ""
class CrewIn(BaseModel): name: str; worker_ids: list[int] = []
class ReportIn(BaseModel):
    site_id: int
    report_date: date = Field(default_factory=date.today)
    author: str = "Rukovodilac"
    status: str = "draft"
    worker_ids: list[int] = []
    worker_count: int = 0
    crew_name: str = ""
    vehicle_count: int = 0
    work_description: str = ""
    notes: str = ""
    weather: str = ""

def site_json(s: Site, dbs: Session):
    latest = dbs.query(Report).filter_by(site_id=s.id).order_by(Report.report_date.desc()).first()
    return {"id":s.id,"name":s.name,"address":s.address,"city":s.city,"latitude":s.latitude,"longitude":s.longitude,"active":s.active,"latest_report_date":latest.report_date.isoformat() if latest else None}
def report_json(r: Report, dbs: Session):
    s = dbs.get(Site, r.site_id)
    photos = dbs.query(Photo).filter_by(report_id=r.id).all()
    return {"id":r.id,"site_id":r.site_id,"site_name":s.name if s else "","site_address":s.address if s else "","report_date":r.report_date.isoformat(),"author":r.author,"status":r.status,"worker_ids":json.loads(r.worker_ids or "[]"),"worker_names":json.loads(r.worker_names or "[]"),"worker_count":r.worker_count,"crew_name":r.crew_name,"vehicle_count":r.vehicle_count,"work_description":r.work_description,"notes":r.notes,"weather":r.weather,"created_at":r.created_at.isoformat(),"updated_at":r.updated_at.isoformat(),"photos":[{"id":p.id,"url":f"/uploads/{p.filename}","caption":p.caption} for p in photos]}
def save_report(data: ReportIn, dbs: Session, existing: Report | None = None):
    if data.status not in ("draft", "sent"): raise HTTPException(422,"Neispravan status.")
    site = dbs.get(Site, data.site_id)
    if not site: raise HTTPException(404,"Gradilište nije pronađeno.")
    r = existing or Report(site_id=data.site_id, report_date=data.report_date)
    if existing and (existing.site_id != data.site_id or existing.report_date != data.report_date):
        raise HTTPException(409,"Jedan izveštaj po gradilištu i danu; promenite postojeći izveštaj.")
    r.author=data.author; r.status=data.status; r.worker_ids=json.dumps(data.worker_ids)
    r.worker_names=json.dumps([w.name for w in dbs.query(Worker).filter(Worker.id.in_(data.worker_ids)).all()])
    r.worker_count=len(data.worker_ids) if data.worker_ids else data.worker_count
    r.crew_name=data.crew_name; r.vehicle_count=data.vehicle_count; r.work_description=data.work_description; r.notes=data.notes; r.weather=data.weather
    dbs.add(r); dbs.commit(); dbs.refresh(r); return r

@app.get("/api/health")
def health(): return {"ok":True,"app":"Cerato Lux"}

@app.get("/api/sites")
def list_sites(db: Session=Depends(db)): return [site_json(s,db) for s in db.query(Site).order_by(Site.active.desc(),Site.name).all()]
@app.post("/api/sites")
def create_site(data: SiteIn, db: Session=Depends(db)):
    s=Site(**data.model_dump()); db.add(s); db.commit(); db.refresh(s); return site_json(s,db)
@app.put("/api/sites/{sid}")
def update_site(sid:int,data:SiteIn,db:Session=Depends(db)):
    s=db.get(Site,sid)
    if not s: raise HTTPException(404,"Gradilište nije pronađeno.")
    for k,v in data.model_dump().items(): setattr(s,k,v)
    db.commit(); return site_json(s,db)
@app.delete("/api/sites/{sid}")
def archive_site(sid:int,db:Session=Depends(db)):
    s=db.get(Site,sid)
    if not s: raise HTTPException(404,"Gradilište nije pronađeno.")
    s.active=False; db.commit(); return {"ok":True}

@app.get("/api/workers")
def list_workers(db:Session=Depends(db)): return [{"id":w.id,"name":w.name,"role":w.role,"active":w.active} for w in db.query(Worker).order_by(Worker.active.desc(),Worker.name).all()]
@app.post("/api/workers")
def create_worker(data:WorkerIn,db:Session=Depends(db)):
    w=Worker(**data.model_dump()); db.add(w); db.commit(); db.refresh(w); return {"id":w.id,"name":w.name,"role":w.role,"active":w.active}
@app.patch("/api/workers/{wid}")
def archive_worker(wid:int,db:Session=Depends(db)):
    w=db.get(Worker,wid)
    if not w: raise HTTPException(404,"Radnik nije pronađen.")
    w.active=False; db.commit(); return {"ok":True}
@app.get("/api/crews")
def list_crews(db:Session=Depends(db)):
    return [{"id":c.id,"name":c.name,"worker_ids":[x.worker_id for x in db.query(CrewWorker).filter_by(crew_id=c.id).all()]} for c in db.query(Crew).order_by(Crew.name).all()]
@app.post("/api/crews")
def create_crew(data:CrewIn,db:Session=Depends(db)):
    c=Crew(name=data.name); db.add(c); db.flush()
    for wid in data.worker_ids: db.add(CrewWorker(crew_id=c.id,worker_id=wid))
    db.commit(); db.refresh(c); return {"id":c.id,"name":c.name,"worker_ids":data.worker_ids}

@app.get("/api/reports")
def list_reports(q:str="",site_ids:str="",status:str="",from_date:date|None=None,to_date:date|None=None,with_photos:bool=False,sort:str="newest",worker_id:int|None=None,db:Session=Depends(db)):
    query=db.query(Report)
    if q: query=query.filter(or_(Report.work_description.ilike(f"%{q}%"),Report.notes.ilike(f"%{q}%"),Report.author.ilike(f"%{q}%")))
    ids=[int(x) for x in site_ids.split(",") if x.strip().isdigit()]
    if ids: query=query.filter(Report.site_id.in_(ids))
    if status in ("draft","sent"): query=query.filter(Report.status==status)
    if from_date: query=query.filter(Report.report_date>=from_date)
    if to_date: query=query.filter(Report.report_date<=to_date)
    if worker_id: query=query.filter(Report.worker_ids.like(f"%{worker_id}%"))
    rows=query.order_by(Report.updated_at.desc() if sort=="updated" else Report.report_date.asc() if sort=="oldest" else Report.report_date.desc()).all()
    if with_photos: rows=[r for r in rows if db.query(Photo.id).filter_by(report_id=r.id).first()]
    return [report_json(r,db) for r in rows]
@app.get("/api/reports/{rid}")
def get_report(rid:int,db:Session=Depends(db)):
    r=db.get(Report,rid)
    if not r: raise HTTPException(404,"Izveštaj nije pronađen.")
    return report_json(r,db)
@app.post("/api/reports")
def create_report(data:ReportIn,db:Session=Depends(db)):
    if db.query(Report).filter_by(site_id=data.site_id,report_date=data.report_date).first(): raise HTTPException(409,"Za ovo gradilište već postoji izveštaj za izabrani dan.")
    return report_json(save_report(data,db),db)
@app.put("/api/reports/{rid}")
def update_report(rid:int,data:ReportIn,db:Session=Depends(db)):
    r=db.get(Report,rid)
    if not r: raise HTTPException(404,"Izveštaj nije pronađen.")
    return report_json(save_report(data,db,r),db)
@app.delete("/api/reports/{rid}")
def delete_report(rid:int,db:Session=Depends(db)):
    r=db.get(Report,rid)
    if not r: raise HTTPException(404,"Izveštaj nije pronađen.")
    for p in db.query(Photo).filter_by(report_id=rid):
        try: (UPLOAD_DIR/p.filename).unlink()
        except FileNotFoundError: pass
        db.delete(p)
    db.delete(r); db.commit(); return {"ok":True}
@app.post("/api/reports/{rid}/photos")
async def add_photo(rid:int,file:UploadFile=File(...),db:Session=Depends(db)):
    if not db.get(Report,rid): raise HTTPException(404,"Izveštaj nije pronađen.")
    if file.content_type not in ("image/jpeg","image/png","image/webp"): raise HTTPException(415,"Podržani formati su JPG, PNG i WebP.")
    raw=await file.read()
    if len(raw)>12*1024*1024: raise HTTPException(413,"Fotografija može imati najviše 12 MB.")
    ext={"image/jpeg":".jpg","image/png":".png","image/webp":".webp"}[file.content_type]
    name=f"{uuid.uuid4().hex}{ext}"; path=UPLOAD_DIR/name
    path.write_bytes(raw)
    try:
        with Image.open(path) as im:
            im.thumbnail((2000,2000))
            temp=path.with_suffix(".optimized.jpg")
            im.convert("RGB").save(temp,"JPEG",quality=84,optimize=True)
        path.unlink(); temp.rename(path); name=temp.name.removesuffix(".optimized.jpg")+".jpg"
        if name!=path.name: path.rename(UPLOAD_DIR/name)
    except Exception:
        path.unlink(missing_ok=True); raise HTTPException(415,"Fajl nije ispravna fotografija.")
    p=Photo(report_id=rid,filename=name); db.add(p); db.commit(); db.refresh(p); return {"id":p.id,"url":f"/uploads/{p.filename}","caption":""}

@app.get("/api/weather")
def weather(site_id:int,report_date:date=Query(default_factory=date.today),db:Session=Depends(db)):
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
def weather_text(code):
    return {0:"Vedro",1:"Pretežno vedro",2:"Delimično oblačno",3:"Oblačno",45:"Magla",48:"Magla",51:"Slaba rosulja",53:"Rosulja",55:"Jaka rosulja",61:"Slaba kiša",63:"Kiša",65:"Jaka kiša",71:"Slab sneg",73:"Sneg",75:"Jak sneg",80:"Pljuskovi",81:"Pljuskovi",82:"Jaki pljuskovi",95:"Grmljavina",96:"Grmljavina",99:"Grmljavina"}.get(code,"Promenljivo")

@app.get("/api/summary")
def summary(db:Session=Depends(db)):
    sites=db.query(Site).filter_by(active=True).all(); reports=db.query(Report).all(); today=date.today()
    return {"site_count":len(sites),"today_reports":sum(r.report_date==today for r in reports),"draft_count":sum(r.status=="draft" for r in reports),"report_count":len(reports)}
