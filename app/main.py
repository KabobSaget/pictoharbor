import os, io, json, uuid, hashlib, mimetypes
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks, Query
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from PIL import Image, ExifTags
from sqlalchemy import create_engine, Column, String, Text, DateTime, Integer
from sqlalchemy.orm import declarative_base, sessionmaker
from dotenv import load_dotenv

load_dotenv()
BASE = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE / "data"))
UPLOAD_DIR = DATA_DIR / "originals"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'pictoharbor.db'}")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

class Asset(Base):
    __tablename__ = "assets"
    id = Column(String, primary_key=True)
    original_filename = Column(String, nullable=False)
    proposed_filename = Column(String)
    display_filename = Column(String)
    storage_key = Column(String, nullable=False)
    mime_type = Column(String)
    file_size = Column(Integer)
    sha256 = Column(String, index=True)
    capture_date = Column(String)
    camera_model = Column(String)
    width = Column(Integer)
    height = Column(Integer)
    description = Column(Text)
    category = Column(String, index=True)
    tags_json = Column(Text, default="[]")
    visible_text = Column(Text)
    confidence = Column(Integer, default=0)
    status = Column(String, default="queued", index=True)
    collection = Column(String, default="Needs Review")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(bind=engine)
app = FastAPI(title="PictoHarbor MVP", version="0.1.0")
app.mount("/static", StaticFiles(directory=BASE / "app" / "static"), name="static")

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".tif", ".tiff", ".heic", ".heif"}

def s3_client():
    import boto3
    return boto3.client("s3", region_name=os.getenv("AWS_REGION", "us-west-2"))

def is_s3():
    return os.getenv("STORAGE_BACKEND", "local").lower() == "s3"

def local_temp_path(name):
    temp_dir = DATA_DIR / ".tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    return temp_dir / name

def sha256_file(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def read_metadata(path: Path):
    result = {"capture_date": None, "camera_model": None, "width": None, "height": None}
    try:
        with Image.open(path) as im:
            result["width"], result["height"] = im.size
            exif = im.getexif()
            tags = {ExifTags.TAGS.get(k, str(k)): v for k, v in exif.items()}
            dt = tags.get("DateTimeOriginal") or tags.get("DateTime")
            if dt:
                result["capture_date"] = str(dt).replace(":", "-", 2)
            make, model = tags.get("Make"), tags.get("Model")
            if model:
                result["camera_model"] = f"{make or ''} {model}".strip()
    except Exception:
        pass
    return result

def analyze_with_openai(path: Path, filename: str):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    try:
        from openai import OpenAI
        import base64
        client = OpenAI(api_key=api_key)
        mime = mimetypes.guess_type(filename)[0] or "image/jpeg"
        if mime == "image/heic" or mime == "image/heif":
            return None
        encoded = base64.b64encode(path.read_bytes()).decode("utf-8")
        prompt = """Analyze this photograph for a personal photo library. Return JSON only with:
description (one concise factual sentence), category (one of People, Animals, Plants & Nature, Vehicles & Motorsports, Travel & Locations, Sports, Events, Architecture, Food, Products, Documents, Screenshots, Artwork, Miscellaneous), subject (short filename-safe subject), tags (array of 3-8 concise tags), visible_text (text clearly readable in image or empty string), confidence (integer 0-100). Do not identify people by name, infer sensitive traits, or invent species, locations, dates, or events. If uncertain, say so."""
        response = client.chat.completions.create(
            model=os.getenv("OPENAI_VISION_MODEL", "gpt-4.1-mini"),
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}}
            ]}],
            max_tokens=500
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        return {"_error": str(e)}

def analyze_asset(asset_id: str):
    db = SessionLocal()
    try:
        asset = db.get(Asset, asset_id)
        if not asset:
            return
        path = UPLOAD_DIR / asset.storage_key
        if is_s3():
            path = local_temp_path(asset.storage_key)
            s3_client().download_file(os.environ["S3_BUCKET"], asset.storage_key, str(path))
        result = analyze_with_openai(path, asset.original_filename)
        if is_s3():
            path.unlink(missing_ok=True)
        if result is None:
            asset.status = "needs_ai_setup"
            asset.description = "AI analysis has not run. Configure OPENAI_API_KEY and retry."
            asset.category = "Needs Review"
            asset.proposed_filename = asset.original_filename
        elif "_error" in result:
            asset.status = "analysis_error"
            asset.description = "AI analysis could not be completed. Retry after checking provider configuration."
            asset.category = "Needs Review"
            asset.proposed_filename = asset.original_filename
        else:
            subject = str(result.get("subject") or "photo").strip()
            date = (asset.capture_date or asset.created_at.strftime("%Y-%m-%d")).replace(":", "-")[:10]
            category = str(result.get("category") or "Miscellaneous")
            safe_subject = "-".join("".join(c if c.isalnum() else " " for c in subject).split())[:55] or "photo"
            ext = Path(asset.original_filename).suffix.lower()
            asset.description = str(result.get("description") or "")
            asset.category = category
            asset.tags_json = json.dumps(result.get("tags") or [])
            asset.visible_text = str(result.get("visible_text") or "")
            asset.confidence = max(0, min(100, int(result.get("confidence") or 0)))
            asset.proposed_filename = f"{date}_{safe_subject}{ext}"
            asset.status = "ready_for_review"
        db.commit()
    finally:
        db.close()

@app.get("/", response_class=HTMLResponse)
def home():
    return FileResponse(BASE / "app" / "static" / "index.html")

@app.get("/api/health")
def health():
    return {"status": "ok", "ai_configured": bool(os.getenv("OPENAI_API_KEY")), "storage": os.getenv("STORAGE_BACKEND", "local")}

@app.post("/api/assets/upload")
async def upload_assets(background_tasks: BackgroundTasks, files: list[UploadFile] = File(...)):
    if len(files) > 100:
        raise HTTPException(400, "Maximum 100 photographs per batch.")
    created = []
    db = SessionLocal()
    try:
        for upload in files:
            filename = Path(upload.filename or "photo.jpg").name
            if Path(filename).suffix.lower() not in IMAGE_EXTS:
                continue
            content = await upload.read()
            if not content:
                continue
            if len(content) > 40 * 1024 * 1024:
                continue
            digest = hashlib.sha256(content).hexdigest()
            duplicate = db.query(Asset).filter(Asset.sha256 == digest).first()
            if duplicate:
                created.append({"id": duplicate.id, "filename": filename, "duplicate": True})
                continue
            asset_id = str(uuid.uuid4())
            stored_name = f"{asset_id}{Path(filename).suffix.lower()}"
            target = local_temp_path(stored_name)
            target.write_bytes(content)
            meta = read_metadata(target)
            if is_s3():
                bucket = os.getenv("S3_BUCKET")
                if not bucket:
                    target.unlink(missing_ok=True)
                    raise HTTPException(500, "STORAGE_BACKEND=s3 requires S3_BUCKET.")
                s3_client().put_object(
                    Bucket=bucket, Key=stored_name, Body=content,
                    ContentType=upload.content_type or "application/octet-stream",
                    ServerSideEncryption="AES256"
                )
                target.unlink(missing_ok=True)
            else:
                local_target = UPLOAD_DIR / stored_name
                local_target.write_bytes(content)
                target.unlink(missing_ok=True)
            asset = Asset(
                id=asset_id, original_filename=filename, display_filename=filename,
                storage_key=stored_name, mime_type=upload.content_type,
                file_size=len(content), sha256=digest, **meta
            )
            db.add(asset)
            db.commit()
            created.append({"id": asset_id, "filename": filename, "duplicate": False})
            background_tasks.add_task(analyze_asset, asset_id)
        return {"accepted": len([x for x in created if not x["duplicate"]]), "items": created}
    finally:
        db.close()

@app.get("/api/assets")
def list_assets(status: Optional[str] = None, q: Optional[str] = None, category: Optional[str] = None, limit: int = Query(200, le=500)):
    db = SessionLocal()
    try:
        query = db.query(Asset)
        if status: query = query.filter(Asset.status == status)
        if category: query = query.filter(Asset.category == category)
        if q:
            like = f"%{q}%"
            query = query.filter((Asset.original_filename.ilike(like)) | (Asset.display_filename.ilike(like)) | (Asset.description.ilike(like)) | (Asset.category.ilike(like)) | (Asset.tags_json.ilike(like)) | (Asset.visible_text.ilike(like)))
        assets = query.order_by(Asset.created_at.desc()).limit(limit).all()
        return [serialize(a) for a in assets]
    finally: db.close()

def serialize(a):
    return {"id":a.id, "original_filename":a.original_filename, "proposed_filename":a.proposed_filename,
            "display_filename":a.display_filename, "description":a.description, "category":a.category,
            "tags":json.loads(a.tags_json or "[]"), "visible_text":a.visible_text, "confidence":a.confidence,
            "status":a.status, "collection":a.collection, "capture_date":a.capture_date,
            "file_size":a.file_size, "width":a.width, "height":a.height, "created_at":a.created_at.isoformat()}

class Decision(BaseModel):
    action: str
    filename: Optional[str] = None
    collection: Optional[str] = None

@app.post("/api/assets/{asset_id}/decision")
def decide(asset_id: str, decision: Decision):
    if decision.action not in {"approve", "reject"}:
        raise HTTPException(400, "Action must be approve or reject.")
    db = SessionLocal()
    try:
        a = db.get(Asset, asset_id)
        if not a: raise HTTPException(404, "Asset not found.")
        if decision.action == "approve":
            a.display_filename = decision.filename or a.proposed_filename or a.original_filename
            a.collection = decision.collection or a.category or "Uncategorized"
            a.status = "approved"
        else:
            a.status = "rejected"
        db.commit()
        return serialize(a)
    finally: db.close()

@app.post("/api/assets/{asset_id}/reanalyze")
def reanalyze(asset_id: str, background_tasks: BackgroundTasks):
    db = SessionLocal()
    try:
        a = db.get(Asset, asset_id)
        if not a: raise HTTPException(404, "Asset not found.")
        a.status = "queued"
        db.commit()
        background_tasks.add_task(analyze_asset, asset_id)
        return {"queued": True}
    finally: db.close()

@app.get("/api/assets/{asset_id}/image")
def get_image(asset_id: str):
    db = SessionLocal()
    try:
        a = db.get(Asset, asset_id)
        if not a: raise HTTPException(404, "Asset not found.")
        if is_s3():
            bucket = os.getenv("S3_BUCKET")
            if not bucket: raise HTTPException(500, "S3_BUCKET is not configured.")
            try:
                obj = s3_client().get_object(Bucket=bucket, Key=a.storage_key)
                return StreamingResponse(obj["Body"].iter_chunks(), media_type=a.mime_type or "application/octet-stream")
            except Exception:
                raise HTTPException(404, "Image unavailable in object storage.")
        path = UPLOAD_DIR / a.storage_key
        if not path.exists(): raise HTTPException(404, "Image unavailable.")
        return FileResponse(path, media_type=a.mime_type or "application/octet-stream")
    finally: db.close()

@app.get("/api/stats")
def stats():
    db = SessionLocal()
    try:
        total = db.query(Asset).count()
        pending = db.query(Asset).filter(Asset.status.in_(["queued","ready_for_review","needs_ai_setup","analysis_error"])).count()
        approved = db.query(Asset).filter(Asset.status == "approved").count()
        return {"total":total, "pending":pending, "approved":approved}
    finally: db.close()
