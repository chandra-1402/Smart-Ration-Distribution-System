import os
import base64
import cv2
import numpy as np
from PIL import Image
from typing import Optional, List, Dict
from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import text, func, inspect
import asyncio
from datetime import datetime

import models
from database import get_db, engine, Base, UPLOADS_DIR, FACES_DIR, AUDIT_DIR, IS_POSTGRES, DATA_DIR

app = FastAPI(title="Smart Ration Distribution API")

# Initialize OpenCV SFace & YuNet Deep Learning Biometric Engine (Lightweight, Cloud-Optimized)
MODELS_DIR = os.path.join(os.path.dirname(__file__), "models_onnx")
YUNET_PATH = os.path.join(MODELS_DIR, "face_detection_yunet_2023mar.onnx")
SFACE_PATH = os.path.join(MODELS_DIR, "face_recognition_sface_2021dec.onnx")

print("Loading OpenCV YuNet & SFace Biometric Engine...")
face_detector = cv2.FaceDetectorYN.create(YUNET_PATH, "", (320, 320), 0.5, 0.3, 5000)
face_recognizer = cv2.FaceRecognizerSF.create(SFACE_PATH, "")
print("OpenCV YuNet & SFace Biometric Engine Ready.")

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Force No-Cache for all static assets and HTML to prevent Cloudflare/Browser cache stale versions
@app.middleware("http")
async def add_no_cache_headers(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static/") or path.startswith("/uploads/") or path in ["/", "/admin", "/user", "/portal", "/beneficiary", "/dealer"]:
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# In-memory store for active dispenses
active_dispenses: Dict[str, dict] = {}

# Hardware Mode config
HARDWARE_MODE = True
hardware_active_job: dict = None
last_hardware_sync_time = None
hardware_diagnostics: dict = {}

def ensure_schema_migrations():
    """Safely create new tables and add new columns to SQLite or PostgreSQL without disturbing existing records."""
    Base.metadata.create_all(bind=engine)
    default_month = datetime.now().strftime("%Y-%m")
    bool_false = "FALSE" if IS_POSTGRES else "0"
    dt_type = "TIMESTAMP" if IS_POSTGRES else "DATETIME"
    inspector = inspect(engine)

    with engine.connect() as conn:
        cols = [c["name"] for c in inspector.get_columns("beneficiaries")]
        migrations = [
            ("carryover_quantity", "FLOAT DEFAULT 0.0"),
            ("preferred_monthly_limit", "FLOAT"),
            ("current_month_label", f"VARCHAR DEFAULT '{default_month}'"),
            ("bonus_quantity", "FLOAT DEFAULT 0.0"),
            ("bonus_reason", "VARCHAR"),
            ("card_category", "VARCHAR DEFAULT 'PHH'"),
            ("phone_number", "VARCHAR"),
            ("address", "VARCHAR"),
            ("photo_data", "TEXT"),
        ]
        for col_name, col_def in migrations:
            if col_name not in cols:
                conn.execute(text(f"ALTER TABLE beneficiaries ADD COLUMN {col_name} {col_def}"))
        conn.execute(text("UPDATE beneficiaries SET carryover_quantity = 0.0 WHERE carryover_quantity IS NULL"))
        conn.execute(text("UPDATE beneficiaries SET bonus_quantity = 0.0 WHERE bonus_quantity IS NULL"))
        conn.execute(text("UPDATE beneficiaries SET card_category = 'PHH' WHERE card_category IS NULL"))
        conn.execute(text(f"UPDATE beneficiaries SET current_month_label = '{default_month}' WHERE current_month_label IS NULL"))

        fm_cols = [c["name"] for c in inspector.get_columns("family_members")]
        if "photo_data" not in fm_cols:
            conn.execute(text("ALTER TABLE family_members ADD COLUMN photo_data TEXT"))

        ms_cols = [c["name"] for c in inspector.get_columns("machine_settings")]
        ms_first_upgrade = ("govt_issued_total_kg" not in ms_cols)
        ms_migrations = [
            ("machine_capacity_kg", "FLOAT DEFAULT 50.0"),
            ("dealer_reserve_kg", "FLOAT DEFAULT 50.0"),
            ("govt_issued_total_kg", "FLOAT DEFAULT 100.0"),
            ("total_dispensed_stock_kg", "FLOAT DEFAULT 0.0"),
            ("dealer_name", "VARCHAR DEFAULT 'Vikram Singh'"),
            ("dealer_shop_id", "VARCHAR DEFAULT 'FPS-JH-01'"),
            ("hopper_unlocked", f"BOOLEAN DEFAULT {bool_false}"),
        ]
        for col_name, col_def in ms_migrations:
            if col_name not in ms_cols:
                conn.execute(text(f"ALTER TABLE machine_settings ADD COLUMN {col_name} {col_def}"))
        conn.execute(text("UPDATE machine_settings SET machine_capacity_kg = 50.0 WHERE machine_capacity_kg IS NULL"))
        conn.execute(text("UPDATE machine_settings SET total_dispensed_stock_kg = 0.0 WHERE total_dispensed_stock_kg IS NULL"))
        conn.execute(text("UPDATE machine_settings SET dealer_name = 'Vikram Singh' WHERE dealer_name IS NULL"))
        conn.execute(text("UPDATE machine_settings SET dealer_shop_id = 'FPS-JH-01' WHERE dealer_shop_id IS NULL"))
        if ms_first_upgrade:
            conn.execute(text("UPDATE machine_settings SET machine_capacity_kg = 50.0, hopper_stock_kg = 50.0, dealer_reserve_kg = 50.0, govt_issued_total_kg = 100.0, total_dispensed_stock_kg = 0.0, low_stock_threshold_kg = 10.0"))

        sr_cols = [c["name"] for c in inspector.get_columns("stock_refills")]
        sr_migrations = [
            ("dealer_name", "VARCHAR DEFAULT 'Vikram Singh'"),
            ("dealer_shop_id", "VARCHAR DEFAULT 'FPS-JH-01'"),
            ("verification_status", "VARCHAR DEFAULT 'PENDING'"),
            ("admin_notes", "VARCHAR"),
            ("verified_at", dt_type),
        ]
        for col_name, col_def in sr_migrations:
            if col_name not in sr_cols:
                conn.execute(text(f"ALTER TABLE stock_refills ADD COLUMN {col_name} {col_def}"))
        conn.execute(text("UPDATE stock_refills SET verification_status = 'PENDING' WHERE verification_status IS NULL"))

        gsi_cols = [c["name"] for c in inspector.get_columns("govt_stock_issues")]
        if "dealer_name" not in gsi_cols:
            conn.execute(text("ALTER TABLE govt_stock_issues ADD COLUMN dealer_name VARCHAR DEFAULT 'Vikram Singh'"))

        bal_cols = [c["name"] for c in inspector.get_columns("biometric_audit_logs")]
        if "snapshot_data" not in bal_cols:
            conn.execute(text("ALTER TABLE biometric_audit_logs ADD COLUMN snapshot_data TEXT"))
        conn.commit()

def get_machine_settings(db: Session) -> models.MachineSettings:
    """Fetch singleton MachineSettings record, creating it with defaults if missing."""
    settings = db.query(models.MachineSettings).filter(models.MachineSettings.id == 1).first()
    if not settings:
        settings = models.MachineSettings(
            id=1,
            machine_capacity_kg=50.0,
            hopper_stock_kg=50.0,
            dealer_reserve_kg=50.0,
            govt_issued_total_kg=100.0,
            total_loaded_kg=50.0,
            low_stock_threshold_kg=10.0,
            dealer_name="Vikram Singh",
            dealer_shop_id="FPS-JH-01",
            is_locked=False,
            hardware_mode=HARDWARE_MODE
        )
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings

def create_dealer_alert_if_needed(db: Session, settings: models.MachineSettings):
    """Automatically notify the responsible Dealer immediately when machine container runs low or empty."""
    stock = round(settings.hopper_stock_kg or 0.0, 3)
    threshold = round(settings.low_stock_threshold_kg or 10.0, 3)
    cap = round(settings.machine_capacity_kg or 50.0, 3)
    shop_id = settings.dealer_shop_id or "FPS-JH-01"

    if stock <= 0:
        existing = db.query(models.DealerNotification).filter(
            models.DealerNotification.alert_type == "OUT_OF_STOCK",
            models.DealerNotification.is_read == False
        ).first()
        if not existing:
            db.add(models.DealerNotification(
                dealer_shop_id=shop_id,
                alert_type="OUT_OF_STOCK",
                title="URGENT: Machine Container Empty (0.00 KG)",
                message=f"Grain container at {shop_id} has reached 0.00 KG! Dispensing is paused. Refill immediately from your {settings.dealer_reserve_kg:.2f} KG shop reserve."
            ))
    elif stock <= threshold:
        existing = db.query(models.DealerNotification).filter(
            models.DealerNotification.alert_type == "LOW_STOCK",
            models.DealerNotification.is_read == False
        ).first()
        if not existing:
            db.add(models.DealerNotification(
                dealer_shop_id=shop_id,
                alert_type="LOW_STOCK",
                title=f"Low Machine Container Alert ({stock:.2f} KG Left)",
                message=f"Container stock dropped to {stock:.2f} / {cap:.2f} KG (below {threshold:.2f} KG threshold). Please refill from your {settings.dealer_reserve_kg:.2f} KG shop reserve."
            ))

def deduct_hopper_stock(db: Session, dispensed_kg: float):
    """Deduct dispensed grain weight from machine container and trigger dealer alert if running low."""
    settings = get_machine_settings(db)
    settings.hopper_stock_kg = round(max(0.0, (settings.hopper_stock_kg or 0.0) - dispensed_kg), 3)
    settings.total_dispensed_stock_kg = round((settings.total_dispensed_stock_kg or 0.0) + dispensed_kg, 3)
    create_dealer_alert_if_needed(db, settings)

def ensure_default_dealer_account(db: Session):
    """Ensure default Dealer login credentials and linked Dealer ledger record exist."""
    import bcrypt as _bcrypt
    dealer = db.query(models.Admin).filter(models.Admin.email == "dealer@smartration.gov").first()
    if not dealer:
        pw_hash = _bcrypt.hashpw("dealer123".encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")
        db.add(models.Admin(email="dealer@smartration.gov", password_hash=pw_hash, role="dealer"))
        db.commit()

    settings = get_machine_settings(db)
    if db.query(models.Dealer).count() == 0:
        supplied = round(settings.govt_issued_total_kg or 100.0, 3)
        reserve = round(settings.dealer_reserve_kg or 50.0, 3)
        filled = round(max(0.0, supplied - reserve), 3)
        shop_id = (settings.dealer_shop_id or "FPS-JH-01").strip().upper()
        name = (settings.dealer_name or "Vikram Singh").strip()
        pw_hash = _bcrypt.hashpw("dealer123".encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")
        db.add(models.Dealer(
            shop_id=shop_id,
            name=name,
            email="dealer@smartration.gov",
            password_hash=pw_hash,
            phone="9876543210",
            address="Ward 4, Ranchi FPS Center",
            machine_id="ESP32_01",
            supplied_kg=supplied,
            filled_kg=filled,
            status="Active"
        ))
        if supplied > 0 and db.query(models.GovtStockIssue).count() == 0:
            db.add(models.GovtStockIssue(
                issued_kg=supplied,
                dealer_shop_id=shop_id,
                dealer_name=name,
                challan_no="FCI-INIT-01",
                notes="Initial Cycle Government Allocation"
            ))
        db.commit()

def _encode_img_data_url(img, max_width: int = 480, quality: int = 85) -> Optional[str]:
    """Encode an OpenCV image to a compact JPEG data URL for persistent DB storage."""
    if img is None:
        return None
    try:
        h, w = img.shape[:2]
        if w > max_width:
            scale = float(max_width) / w
            resized = cv2.resize(img, (max_width, max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        else:
            resized = img
        ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if ok:
            return "data:image/jpeg;base64," + base64.b64encode(buf).decode("ascii")
    except Exception as e:
        print(f"Error encoding face data URL: {e}")
    return None

def _data_url_to_img(data_url: str):
    """Decode a base64 or data URL image into an OpenCV image."""
    if not data_url:
        return None
    try:
        payload = data_url.split(",", 1)[1] if "," in data_url else data_url
        raw_bytes = base64.b64decode(payload)
        np_arr = np.frombuffer(raw_bytes, np.uint8)
        return cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    except Exception as e:
        print(f"Error decoding face image: {e}")
        return None

def _restore_face_to_disk(photo_data: Optional[str], target_filename: str) -> Optional[str]:
    """Ensure a DB-stored face image exists on local disk for serving/OpenCV checks."""
    os.makedirs(FACES_DIR, exist_ok=True)
    disk_path = os.path.join(FACES_DIR, target_filename)
    if os.path.exists(disk_path):
        return disk_path
    img = _data_url_to_img(photo_data) if photo_data else None
    if img is not None:
        cv2.imwrite(disk_path, img)
        return disk_path
    return None

def _resolve_photo_display(photo_url: Optional[str], photo_data: Optional[str]) -> Optional[str]:
    """Return local /uploads path if present on disk, otherwise DB-backed data URL fallback."""
    if photo_url and photo_url.startswith("/uploads/"):
        rel = photo_url.replace("/uploads/", "", 1)
        if os.path.exists(os.path.join(UPLOADS_DIR, rel)):
            return photo_url
    return photo_data or photo_url

def ensure_initial_seed_data(db: Session):
    """Ensure default Admin and initial beneficiaries exist on fresh PostgreSQL/SQLite setups."""
    import bcrypt as _bcrypt
    admin = db.query(models.Admin).filter(models.Admin.email == "admin@smartration.gov").first()
    if not admin:
        pw_hash = _bcrypt.hashpw("admin123".encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")
        db.add(models.Admin(email="admin@smartration.gov", password_hash=pw_hash, role="admin"))
        db.commit()

    # Copy any repo-committed seed face images into UPLOADS_DIR if DATA_DIR points elsewhere
    bundled_faces_dir = os.path.join(os.path.dirname(__file__), "uploads", "faces")
    if os.path.abspath(bundled_faces_dir) != os.path.abspath(FACES_DIR) and os.path.isdir(bundled_faces_dir):
        for fname in os.listdir(bundled_faces_dir):
            if fname.endswith("_registered.jpg"):
                src = os.path.join(bundled_faces_dir, fname)
                dst = os.path.join(FACES_DIR, fname)
                if not os.path.exists(dst):
                    with open(src, "rb") as rf, open(dst, "wb") as wf:
                        wf.write(rf.read())

    if db.query(models.Beneficiary).count() == 0:
        defaults = [
            {"beneficiary_id": "JH1001", "name": "Chandan", "family_members": 1, "monthly_entitlement": 0.5, "photo_url": "/uploads/faces/JH1001_registered.jpg"},
            {"beneficiary_id": "JH1002", "name": "Akshat", "family_members": 2, "monthly_entitlement": 0.5, "photo_url": "/uploads/faces/JH1002_registered.jpg"},
            {"beneficiary_id": "JH1003", "name": "Arif", "family_members": 1, "monthly_entitlement": 0.5, "photo_url": "/uploads/faces/JH1003_registered.jpg"},
            {"beneficiary_id": "JH1004", "name": "Anjali", "family_members": 3, "monthly_entitlement": 0.5, "photo_url": "/uploads/faces/JH1004_registered.jpg"},
        ]
        if os.path.exists(os.path.join(FACES_DIR, "Jh1005_registered.jpg")):
            defaults.append({"beneficiary_id": "Jh1005", "name": "Bhalu", "family_members": 1, "monthly_entitlement": 5.0, "photo_url": "/uploads/faces/Jh1005_registered.jpg"})

        for item in defaults:
            disk_file = os.path.join(FACES_DIR, f"{item['beneficiary_id']}_registered.jpg")
            img = cv2.imread(disk_file) if os.path.exists(disk_file) else None
            db.add(models.Beneficiary(
                beneficiary_id=item["beneficiary_id"],
                name=item["name"],
                family_members=item["family_members"],
                monthly_entitlement=item["monthly_entitlement"],
                collected_quantity=0.0,
                status="Active",
                photo_url=item["photo_url"],
                photo_data=_encode_img_data_url(img) if img is not None else None
            ))
        db.commit()

# Auto-sync schema, initial seed data, & DB-backed beneficiary photos on startup
@app.on_event("startup")
def sync_beneficiary_photos_on_startup():
    global HARDWARE_MODE
    try:
        ensure_schema_migrations()
        db = next(get_db())
        ensure_initial_seed_data(db)
        ensure_default_dealer_account(db)
        settings = get_machine_settings(db)
        HARDWARE_MODE = bool(settings.hardware_mode)

        os.makedirs(FACES_DIR, exist_ok=True)
        os.makedirs(AUDIT_DIR, exist_ok=True)

        beneficiaries = db.query(models.Beneficiary).all()
        updated = False
        for ben in beneficiaries:
            expected_filename = f"{ben.beneficiary_id}_registered.jpg"
            disk_path = os.path.join(FACES_DIR, expected_filename)
            if os.path.exists(disk_path):
                expected_url = f"/uploads/faces/{expected_filename}"
                if ben.photo_url != expected_url:
                    ben.photo_url = expected_url
                    updated = True
                if not ben.photo_data:
                    img = cv2.imread(disk_path)
                    encoded = _encode_img_data_url(img)
                    if encoded:
                        ben.photo_data = encoded
                        updated = True
            elif ben.photo_data:
                if _restore_face_to_disk(ben.photo_data, expected_filename):
                    expected_url = f"/uploads/faces/{expected_filename}"
                    if ben.photo_url != expected_url:
                        ben.photo_url = expected_url
                        updated = True

            for idx, m in enumerate(ben.members or []):
                m_fname = f"{ben.beneficiary_id}_member_{idx + 1}.jpg"
                m_disk = os.path.join(FACES_DIR, m_fname)
                if m.photo_url and m.photo_url.startswith("/uploads/faces/"):
                    m_fname = os.path.basename(m.photo_url)
                    m_disk = os.path.join(FACES_DIR, m_fname)
                if os.path.exists(m_disk) and not m.photo_data:
                    encoded = _encode_img_data_url(cv2.imread(m_disk))
                    if encoded:
                        m.photo_data = encoded
                        updated = True
                elif not os.path.exists(m_disk) and m.photo_data:
                    _restore_face_to_disk(m.photo_data, m_fname)

        if updated:
            db.commit()
            print("Successfully auto-synced registered face photos on startup.")
    except Exception as e:
        print(f"Startup photo sync notice: {e}")

def find_beneficiary_by_code(db: Session, beneficiary_id: str) -> Optional[models.Beneficiary]:
    """Lookup beneficiary by exact or case-insensitive ID."""
    clean_id = beneficiary_id.strip()
    ben = db.query(models.Beneficiary).filter(models.Beneficiary.beneficiary_id == clean_id).first()
    if not ben:
        ben = db.query(models.Beneficiary).filter(
            func.upper(models.Beneficiary.beneficiary_id) == clean_id.upper()
        ).first()
    return ben

def serialize_beneficiary(b: models.Beneficiary) -> dict:
    """Serialize beneficiary record along with family members, bonus, carry-over, and limits."""
    members_list = [{
        "id": m.id,
        "name": m.name,
        "relation": m.relation,
        "age": m.age,
        "photo_url": _resolve_photo_display(m.photo_url, getattr(m, "photo_data", None))
    } for m in (b.members or [])]

    return {
        "id": b.id,
        "beneficiary_id": b.beneficiary_id,
        "name": b.name,
        "family_members": b.family_members,
        "members": members_list,
        "monthly_entitlement": round(b.monthly_entitlement or 0.0, 3),
        "bonus_quantity": round(b.bonus_quantity or 0.0, 3),
        "bonus_reason": b.bonus_reason,
        "carryover_quantity": round(b.carryover_quantity or 0.0, 3),
        "total_quota": b.total_quota,
        "collected_quantity": round(b.collected_quantity or 0.0, 3),
        "remaining_quantity": b.remaining_quantity,
        "preferred_monthly_limit": round(b.preferred_monthly_limit, 3) if b.preferred_monthly_limit is not None else None,
        "withdrawable_now": b.withdrawable_now,
        "reserved_for_next_month": b.reserved_for_next_month,
        "current_month_label": b.current_month_label or datetime.now().strftime("%Y-%m"),
        "card_category": b.card_category or "PHH",
        "phone_number": b.phone_number or "",
        "address": b.address or "",
        "status": b.status,
        "photo_url": _resolve_photo_display(b.photo_url, getattr(b, "photo_data", None))
    }

class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                pass

manager = ConnectionManager()

# --- Simulation Service ---
async def simulation_task(job_id: str, target_weight: float, beneficiary_id: str):
    current_weight = 0.0
    active_dispenses[job_id] = {"target": target_weight, "current": current_weight, "status": "DISPENSING", "beneficiary_id": beneficiary_id}
    
    while current_weight < target_weight:
        # Simulate realistic weight increase (0.25kg every ~300ms)
        await asyncio.sleep(0.3)
        current_weight = round(min(current_weight + 0.25, target_weight), 2)
        active_dispenses[job_id]["current"] = current_weight
        
        # Broadcast update
        await manager.broadcast({
            "type": "weight:update",
            "payload": {
                "jobId": job_id,
                "beneficiaryId": beneficiary_id,
                "currentWeight": current_weight,
                "targetWeight": target_weight,
                "status": "DISPENSING"
            }
        })
        
        if active_dispenses.get(job_id, {}).get("status") == "STOPPED":
            break

    # Once completed
    if active_dispenses.get(job_id, {}).get("status") != "STOPPED":
        active_dispenses[job_id]["status"] = "COMPLETED"
        await manager.broadcast({
            "type": "weight:update",
            "payload": {
                "jobId": job_id,
                "beneficiaryId": beneficiary_id,
                "currentWeight": target_weight,
                "targetWeight": target_weight,
                "status": "COMPLETED"
            }
        })
        
        # Complete the transaction in the database
        db = next(get_db())
        try:
            # Create transaction
            txn = models.Transaction(
                transaction_id=job_id,
                beneficiary_id=beneficiary_id,
                target_quantity=target_weight,
                actual_quantity=target_weight,
                status=models.TransactionStatus.COMPLETED.value
            )
            db.add(txn)
            
            # Update beneficiary collected quantity & deduct silo stock
            beneficiary = db.query(models.Beneficiary).filter(models.Beneficiary.beneficiary_id == beneficiary_id).first()
            if beneficiary:
                beneficiary.collected_quantity = round((beneficiary.collected_quantity or 0.0) + target_weight, 3)
            deduct_hopper_stock(db, target_weight)
                
            # Update job status
            job = db.query(models.DispenseJob).filter(models.DispenseJob.job_id == job_id).first()
            if job:
                job.status = models.DispenseJobStatus.COMPLETED.value
                job.current_weight = target_weight
                
            db.commit()
        except Exception as e:
            db.rollback()
            print(f"Error finalizing transaction: {e}")
        finally:
            db.close()


# --- Endpoints ---

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)

@app.get("/api/dispense/status")
def get_dispense_status():
    if HARDWARE_MODE:
        if not hardware_active_job:
            return {"status": "IDLE"}
        return {
            "status": hardware_active_job["status"],
            "currentWeight": hardware_active_job.get("current_weight", 0.0),
            "targetWeight": hardware_active_job["target_weight"],
            "beneficiaryId": hardware_active_job["beneficiary_id"],
            "jobId": hardware_active_job["job_id"]
        }
    else:
        if not active_dispenses:
            return {"status": "IDLE"}
        job_id = list(active_dispenses.keys())[0]
        job = active_dispenses[job_id]
        return {
            "status": job["status"],
            "currentWeight": job["current"],
            "targetWeight": job["target"],
            "beneficiaryId": job.get("beneficiary_id", ""),
            "jobId": job_id
        }

from pydantic import BaseModel

class VerifyRequest(BaseModel):
    beneficiary_id: str

@app.post("/api/beneficiaries/verify")
def verify_beneficiary(req: VerifyRequest, db: Session = Depends(get_db)):
    settings = get_machine_settings(db)
    if settings.is_locked:
        reason = settings.lock_reason or "Machine temporarily locked for maintenance/inspection."
        raise HTTPException(status_code=403, detail=f"MACHINE LOCKED: {reason}")
    if (settings.hopper_stock_kg or 0.0) <= 0:
        create_dealer_alert_if_needed(db, settings)
        db.commit()
        raise HTTPException(status_code=400, detail="MACHINE OUT OF STOCK — Responsible Dealer has been notified to refill container.")

    beneficiary = find_beneficiary_by_code(db, req.beneficiary_id)
    
    if not beneficiary:
        raise HTTPException(status_code=404, detail="BENEFICIARY NOT FOUND")
        
    if beneficiary.status != models.BeneficiaryStatus.ACTIVE.value:
        raise HTTPException(status_code=400, detail="BENEFICIARY INACTIVE")
        
    if beneficiary.withdrawable_now <= 0:
        if beneficiary.remaining_quantity > 0:
            raise HTTPException(
                status_code=400,
                detail=f"MONTHLY LIMIT REACHED ({beneficiary.reserved_for_next_month:.2f} KG RESERVED FOR NEXT MONTH)"
            )
        raise HTTPException(status_code=400, detail="QUOTA EXHAUSTED")
        
    return serialize_beneficiary(beneficiary)

class FaceVerifyRequest(BaseModel):
    beneficiary_id: str
    image_base64: str

def extract_face_feature_sface(img_cv2):
    """
    Detects and extracts 128-D deep facial feature vector using YuNet & SFace.
    Returns: (feature_vector, detected: bool)
    """
    try:
        h, w = img_cv2.shape[:2]
        face_detector.setInputSize((w, h))
        _, faces = face_detector.detect(img_cv2)
        if faces is None or len(faces) == 0:
            return None, False
        aligned_face = face_recognizer.alignCrop(img_cv2, faces[0])
        feature = face_recognizer.feature(aligned_face)
        return feature, True
    except Exception as e:
        print(f"SFace feature extraction error: {e}")
        return None, False

def verify_faces_deep(live_img_cv2, reg_img_cv2):
    """
    1:1 Deep Neural Face Verification using 128-D SFace (MobileFaceNet) embeddings.
    Lightweight, runs in ~30ms, <20MB RAM, optimized for cloud deployment.
    """
    feat_live, live_detected = extract_face_feature_sface(live_img_cv2)
    if not live_detected or feat_live is None:
        return {
            "match": False,
            "face_detected_live": False,
            "face_detected_reg": True,
            "confidence": 0.0,
            "detail": "No human face detected in the live camera feed. Please position your face inside the oval."
        }

    feat_reg, reg_detected = extract_face_feature_sface(reg_img_cv2)
    if not reg_detected or feat_reg is None:
        return {
            "match": False,
            "face_detected_live": True,
            "face_detected_reg": False,
            "confidence": 0.0,
            "detail": "Could not detect a clear face in registered beneficiary profile photo. Please re-upload in the Admin Dashboard."
        }

    # Cosine similarity in SFace (standard threshold is 0.363)
    cos_sim = float(face_recognizer.match(feat_live, feat_reg, cv2.FaceRecognizerSF_FR_COSINE))
    
    # Genuine match threshold: cos_sim >= 0.38
    is_match = (cos_sim >= 0.38)
    
    # Map cosine similarity to an intuitive 0-100% confidence percentage:
    # 0.38 threshold maps to ~65%
    # 0.80+ maps to 90-99%
    # 0.05 maps to ~15%
    confidence = round(max(0.0, min(100.0, (cos_sim + 0.15) / 0.95 * 100)), 1)
    
    return {
        "match": is_match,
        "face_detected_live": True,
        "face_detected_reg": True,
        "cos_sim": round(cos_sim, 4),
        "confidence": confidence
    }

def save_registered_face_with_data(beneficiary_id: str, photo_base64: str, filename_override: Optional[str] = None):
    """Save face photo to FACES_DIR and return (photo_url, compressed_data_url) for DB persistence."""
    if not photo_base64:
        return None, None
    try:
        img = _data_url_to_img(photo_base64)
        if img is not None:
            os.makedirs(FACES_DIR, exist_ok=True)
            fname = filename_override or f"{beneficiary_id}_registered.jpg"
            filepath = os.path.join(FACES_DIR, fname)
            cv2.imwrite(filepath, img)
            return f"/uploads/faces/{fname}", _encode_img_data_url(img)
    except Exception as e:
        print(f"Error saving registered face: {e}")
    return None, None

def save_registered_face(beneficiary_id: str, photo_base64: str, filename_override: Optional[str] = None) -> Optional[str]:
    url, _ = save_registered_face_with_data(beneficiary_id, photo_base64, filename_override=filename_override)
    return url

def _encode_audit_snapshot_data_url(img) -> Optional[str]:
    """Encode a compact JPEG data URL (~10KB) so captured verification faces persist even across ephemeral restarts."""
    return _encode_img_data_url(img, max_width=220, quality=78)

def save_audit_snapshot(beneficiary_id: str, img, matched: bool) -> Optional[str]:
    try:
        os.makedirs(AUDIT_DIR, exist_ok=True)
        tag = "MATCH" if matched else "MISMATCH"
        fname = f"{tag}_{beneficiary_id}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.jpg"
        cv2.imwrite(os.path.join(AUDIT_DIR, fname), img)
        return f"/uploads/audit/{fname}"
    except Exception as e:
        print(f"Error saving audit snapshot: {e}")
        return None

@app.post("/api/beneficiaries/verify-face")
def verify_beneficiary_face(req: FaceVerifyRequest, db: Session = Depends(get_db)):
    beneficiary = find_beneficiary_by_code(db, req.beneficiary_id)
    
    if not beneficiary:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
        
    if beneficiary.status != models.BeneficiaryStatus.ACTIVE.value:
        raise HTTPException(status_code=400, detail="Beneficiary is inactive")
        
    if beneficiary.withdrawable_now <= 0:
        raise HTTPException(status_code=400, detail="Quota exhausted for this beneficiary")

    img_data = req.image_base64
    if "," in img_data:
        img_data = img_data.split(",")[1]
        
    try:
        raw_bytes = base64.b64decode(img_data)
        np_arr = np.frombuffer(raw_bytes, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid image data: {str(e)}")

    if img is None:
        raise HTTPException(status_code=400, detail="Could not decode image")

    snap_data = _encode_audit_snapshot_data_url(img)

    # Collect candidate registered faces (primary holder + any registered family members)
    # Restores from DB photo_data seamlessly if local ephemeral disk was cleared
    candidates = []
    if beneficiary.photo_url or getattr(beneficiary, "photo_data", None):
        expected_fname = f"{beneficiary.beneficiary_id}_registered.jpg"
        reg_full_path = None
        if beneficiary.photo_url and beneficiary.photo_url.startswith("/uploads/"):
            rel = beneficiary.photo_url.replace("/uploads/", "", 1)
            cand_path = os.path.join(UPLOADS_DIR, rel)
            if os.path.exists(cand_path):
                reg_full_path = cand_path
        if not reg_full_path:
            fallback_path = os.path.join(FACES_DIR, expected_fname)
            if os.path.exists(fallback_path):
                reg_full_path = fallback_path
            elif getattr(beneficiary, "photo_data", None):
                reg_full_path = _restore_face_to_disk(beneficiary.photo_data, expected_fname)
        if reg_full_path and os.path.exists(reg_full_path):
            candidates.append((None, reg_full_path))

    for idx, member in enumerate(beneficiary.members or []):
        m_path = None
        m_fname = os.path.basename(member.photo_url) if member.photo_url else f"{beneficiary.beneficiary_id}_member_{idx + 1}.jpg"
        if member.photo_url and member.photo_url.startswith("/uploads/"):
            cand_m = os.path.join(UPLOADS_DIR, member.photo_url.replace("/uploads/", "", 1))
            if os.path.exists(cand_m):
                m_path = cand_m
        if not m_path and getattr(member, "photo_data", None):
            m_path = _restore_face_to_disk(member.photo_data, m_fname)
        if m_path and os.path.exists(m_path):
            candidates.append((f"{member.name} ({member.relation})", m_path))

    if not candidates:
        audit_url = save_audit_snapshot(beneficiary.beneficiary_id, img, False)
        db.add(models.BiometricAuditLog(
            beneficiary_id=beneficiary.beneficiary_id,
            attempted_name=beneficiary.name,
            matched=False,
            confidence=0.0,
            cos_sim=0.0,
            snapshot_url=audit_url,
            snapshot_data=snap_data,
            reason="No enrolled reference photo found for beneficiary"
        ))
        db.commit()
        raise HTTPException(
            status_code=400,
            detail=f"No face photo enrolled for {beneficiary.name} ({beneficiary.beneficiary_id}). Please enroll face photo in the Admin Dashboard first."
        )

    best_result = None
    matched_member_name = None
    any_live_detected = True

    for member_label, reg_path in candidates:
        reg_img = cv2.imread(reg_path)
        if reg_img is None:
            continue
        res = verify_faces_deep(img, reg_img)
        if not res.get("face_detected_live"):
            any_live_detected = False
            best_result = res
            break
        if res.get("face_detected_reg"):
            if best_result is None or res.get("cos_sim", -1) > best_result.get("cos_sim", -1):
                best_result = res
                matched_member_name = member_label
            if res.get("match"):
                break

    if best_result is None:
        audit_url = save_audit_snapshot(beneficiary.beneficiary_id, img, False)
        db.add(models.BiometricAuditLog(
            beneficiary_id=beneficiary.beneficiary_id,
            attempted_name=beneficiary.name,
            matched=False,
            confidence=0.0,
            cos_sim=0.0,
            snapshot_url=audit_url,
            snapshot_data=snap_data,
            reason="Could not read registered reference face photo"
        ))
        db.commit()
        raise HTTPException(status_code=500, detail="Could not read registered face image from disk.")

    if not any_live_detected or not best_result.get("face_detected_live"):
        audit_url = save_audit_snapshot(beneficiary.beneficiary_id, img, False)
        db.add(models.BiometricAuditLog(
            beneficiary_id=beneficiary.beneficiary_id,
            attempted_name=beneficiary.name,
            matched=False,
            confidence=0.0,
            cos_sim=0.0,
            snapshot_url=audit_url,
            snapshot_data=snap_data,
            reason="No live face detected in frame"
        ))
        db.commit()
        raise HTTPException(
            status_code=400,
            detail=best_result.get("detail", "No face detected in live camera feed. Please position your face inside the oval.")
        )

    confidence = best_result.get("confidence", 0.0)
    cos_sim = best_result.get("cos_sim", 0.0)

    if not best_result.get("match"):
        audit_url = save_audit_snapshot(beneficiary.beneficiary_id, img, False)
        db.add(models.BiometricAuditLog(
            beneficiary_id=beneficiary.beneficiary_id,
            attempted_name=beneficiary.name,
            matched=False,
            confidence=confidence,
            cos_sim=cos_sim,
            snapshot_url=audit_url,
            snapshot_data=snap_data,
            reason="Face not Matched"
        ))
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="Face not Matched"
        )

    # Save photo snapshot for audit & display
    audit_url = save_audit_snapshot(beneficiary.beneficiary_id, img, True)
    os.makedirs(FACES_DIR, exist_ok=True)
    filename = f"{beneficiary.beneficiary_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.jpg"
    filepath = os.path.join(FACES_DIR, filename)
    cv2.imwrite(filepath, img)
    photo_url = f"/uploads/faces/{filename}"

    db.add(models.BiometricAuditLog(
        beneficiary_id=beneficiary.beneficiary_id,
        attempted_name=beneficiary.name,
        matched=True,
        confidence=confidence,
        cos_sim=cos_sim,
        matched_member_name=matched_member_name,
        snapshot_url=audit_url or photo_url,
        snapshot_data=snap_data,
        reason=f"Verified via {matched_member_name}" if matched_member_name else "Verified Primary Beneficiary"
    ))
    db.commit()

    return {
        "success": True,
        "face_detected": True,
        "liveness_verified": True,
        "match_confidence": confidence,
        "similarity_score": cos_sim,
        "beneficiary_id": beneficiary.beneficiary_id,
        "name": beneficiary.name,
        "matched_member": matched_member_name,
        "photo_url": photo_url,
        "message": f"Biometric Authenticated! Match Confidence: {confidence}%"
    }

@app.post("/api/dispense/reset")
def reset_dispense():
    global hardware_active_job
    hardware_active_job = None
    return {"status": "success"}

class StartDispenseRequest(BaseModel):
    beneficiary_id: str
    requested_quantity: Optional[float] = None

from fastapi import BackgroundTasks

@app.post("/api/dispense/start")
def start_dispensing(req: StartDispenseRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    settings = get_machine_settings(db)
    if settings.is_locked:
        reason = settings.lock_reason or "Machine locked by administrator."
        raise HTTPException(status_code=403, detail=f"MACHINE LOCKED: {reason}")
    if (settings.hopper_stock_kg or 0.0) <= 0:
        create_dealer_alert_if_needed(db, settings)
        db.commit()
        raise HTTPException(status_code=400, detail="MACHINE OUT OF STOCK — Responsible Dealer notified to refill container.")

    beneficiary = find_beneficiary_by_code(db, req.beneficiary_id)
    
    if not beneficiary or beneficiary.withdrawable_now <= 0:
        raise HTTPException(status_code=400, detail="Cannot start dispense. Invalid beneficiary or available quota exhausted.")
        
    max_allowed = beneficiary.withdrawable_now
    if req.requested_quantity is not None:
        if req.requested_quantity <= 0:
            raise HTTPException(status_code=400, detail="Requested quantity must be greater than 0 KG.")
        if req.requested_quantity > max_allowed + 1e-6:
            raise HTTPException(
                status_code=400,
                detail=f"Requested quantity ({req.requested_quantity:.2f} KG) exceeds available limit ({max_allowed:.2f} KG)."
            )
        target_weight = round(min(req.requested_quantity, max_allowed), 3)
    else:
        target_weight = max_allowed

    if target_weight > (settings.hopper_stock_kg or 0.0) + 1e-6:
        create_dealer_alert_if_needed(db, settings)
        db.commit()
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient grain in machine container ({settings.hopper_stock_kg:.2f} KG left). Responsible Dealer notified to refill."
        )

    job_id = f"TXN-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    
    # Create job in db
    new_job = models.DispenseJob(
        job_id=job_id,
        beneficiary_id=beneficiary.beneficiary_id,
        target_weight=target_weight,
        status=models.DispenseJobStatus.DISPENSING.value
    )
    db.add(new_job)
    db.commit()
    
    # Start simulation task or hardware handoff
    if not HARDWARE_MODE:
        background_tasks.add_task(simulation_task, job_id, target_weight, beneficiary.beneficiary_id)
    else:
        global hardware_active_job
        hardware_active_job = {
            "job_id": job_id,
            "target_weight": target_weight,
            "beneficiary_id": beneficiary.beneficiary_id,
            "beneficiary_name": beneficiary.name,
            "status": "DISPENSING"
        }
    
    return {"job_id": job_id, "target_weight": target_weight, "status": "DISPENSING"}

class HardwareSyncRequest(BaseModel):
    device_id: str
    current_weight: float
    sensors: dict = None

@app.post("/api/hardware/sync")
async def hardware_sync(req: HardwareSyncRequest, db: Session = Depends(get_db)):
    global hardware_active_job
    global last_hardware_sync_time
    global hardware_diagnostics
    
    # Update heartbeat timestamp
    last_hardware_sync_time = datetime.now()
    if req.sensors:
        hardware_diagnostics = req.sensors
    
    if not hardware_active_job:
        return {"status": "IDLE"}
        
    settings = get_machine_settings(db)
    if settings.is_locked:
        hardware_active_job["status"] = "COMPLETED"
        return {"status": "STOP", "target_weight": hardware_active_job["target_weight"], "job_id": hardware_active_job["job_id"], "beneficiary_name": hardware_active_job.get("beneficiary_name", "")}
        
    job_id = hardware_active_job["job_id"]
    target_weight = hardware_active_job["target_weight"]
    beneficiary_id = hardware_active_job["beneficiary_id"]
    beneficiary_name = hardware_active_job.get("beneficiary_name", "")
    
    # Store current weight for polling fallback
    hardware_active_job["current_weight"] = req.current_weight
    
    # Broadcast current weight to frontend via WebSocket
    await manager.broadcast({
        "type": "weight:update",
        "payload": {
            "jobId": job_id,
            "beneficiaryId": beneficiary_id,
            "currentWeight": req.current_weight,
            "targetWeight": target_weight,
            "status": hardware_active_job["status"]
        }
    })
    
    # Check if job is completed
    if req.current_weight >= target_weight and hardware_active_job["status"] != "COMPLETED":
        hardware_active_job["status"] = "COMPLETED"
        
        # Broadcast final completion
        await manager.broadcast({
            "type": "weight:update",
            "payload": {
                "jobId": job_id,
                "beneficiaryId": beneficiary_id,
                "currentWeight": req.current_weight,
                "targetWeight": target_weight,
                "status": "COMPLETED"
            }
        })
        
        # Save transaction in DB
        try:
            txn = models.Transaction(
                transaction_id=job_id,
                beneficiary_id=beneficiary_id,
                target_quantity=target_weight,
                actual_quantity=req.current_weight,
                status=models.TransactionStatus.COMPLETED.value
            )
            db.add(txn)
            
            beneficiary = db.query(models.Beneficiary).filter(models.Beneficiary.beneficiary_id == beneficiary_id).first()
            if beneficiary:
                beneficiary.collected_quantity = round((beneficiary.collected_quantity or 0.0) + req.current_weight, 3)
            deduct_hopper_stock(db, req.current_weight)
                
            job = db.query(models.DispenseJob).filter(models.DispenseJob.job_id == job_id).first()
            if job:
                job.status = models.DispenseJobStatus.COMPLETED.value
                job.current_weight = req.current_weight
                
            db.commit()
        except Exception as e:
            db.rollback()
            print(f"Error finalizing hardware transaction: {e}")
            
        # Stop dispensing (do not clear active job yet so frontend can poll it)
        response = {"status": "STOP", "target_weight": target_weight, "job_id": job_id, "beneficiary_name": beneficiary_name}
        return response

        
    # Ensure the hardware stops dispensing when completed
    response_status = hardware_active_job["status"]
    if response_status == "COMPLETED":
        response_status = "STOP"

    return {
        "status": response_status,
        "target_weight": target_weight,
        "job_id": job_id,
        "beneficiary_name": beneficiary_name
    }

class LoginRequest(BaseModel):
    email: str
    password: str

import bcrypt

@app.post("/api/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    admin = db.query(models.Admin).filter(models.Admin.email == req.email).first()
    if not admin:
        raise HTTPException(status_code=401, detail="Invalid credentials")
        
    # Check password
    if not bcrypt.checkpw(req.password.encode('utf-8'), admin.password_hash.encode('utf-8')):
        raise HTTPException(status_code=401, detail="Invalid credentials")
        
    # In a real app we would generate a JWT token. For prototype, just return success.
    return {"token": "dummy_token_123", "role": admin.role}

@app.get("/api/dashboard/stats")
def get_dashboard_stats(db: Session = Depends(get_db)):
    beneficiaries = db.query(models.Beneficiary).all()
    total_beneficiaries = len(beneficiaries)
    
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    today_txns = db.query(models.Transaction).filter(
        models.Transaction.status == models.TransactionStatus.COMPLETED.value,
        models.Transaction.created_at >= today_start
    ).all()
    
    settings = get_machine_settings(db)
    today_count = len(today_txns)
    total_dispensed = round(settings.total_dispensed_stock_kg or 0.0, 3)
    mismatch_alerts = db.query(models.BiometricAuditLog).filter(models.BiometricAuditLog.matched == False).count()
    active_notices = db.query(models.GovtAnnouncement).filter(models.GovtAnnouncement.is_active == True).count()

    not_taken = sum(1 for b in beneficiaries if (b.collected_quantity or 0.0) <= 0)
    partial = sum(1 for b in beneficiaries if (b.collected_quantity or 0.0) > 0 and b.remaining_quantity > 0)
    full = sum(1 for b in beneficiaries if (b.collected_quantity or 0.0) > 0 and b.remaining_quantity <= 0)

    total_quota_pool = round(sum(b.total_quota for b in beneficiaries), 3)
    total_collected_pool = round(sum(b.collected_quantity or 0.0 for b in beneficiaries), 3)
    total_remaining_pool = round(sum(b.remaining_quantity for b in beneficiaries), 3)
    total_bonus_pool = round(sum(b.bonus_quantity or 0.0 for b in beneficiaries), 3)
    total_carryover_pool = round(sum(b.carryover_quantity or 0.0 for b in beneficiaries), 3)

    category_counts: Dict[str, int] = {}
    for b in beneficiaries:
        cat = b.card_category or "PHH"
        category_counts[cat] = category_counts.get(cat, 0) + 1

    # Check Hardware Heartbeat
    machine_status = "ONLINE"
    if settings.is_locked:
        machine_status = "LOCKED"
    elif HARDWARE_MODE:
        global last_hardware_sync_time
        if last_hardware_sync_time:
            delta = (datetime.now() - last_hardware_sync_time).total_seconds()
            if delta >= 5.0:
                machine_status = "OFFLINE"
        else:
            machine_status = "OFFLINE"
    
    return {
        "total_beneficiaries": total_beneficiaries,
        "today_transactions": today_count,
        "ration_dispensed": total_dispensed,
        "machine_status": machine_status,
        "is_locked": bool(settings.is_locked),
        "lock_reason": settings.lock_reason or "",
        "hardware_mode": bool(HARDWARE_MODE),
        "hopper_stock_kg": round(settings.hopper_stock_kg or 0.0, 3),
        "total_loaded_kg": round(settings.total_loaded_kg or 0.0, 3),
        "low_stock_threshold_kg": round(settings.low_stock_threshold_kg or 15.0, 3),
        "is_low_stock": (settings.hopper_stock_kg or 0.0) <= (settings.low_stock_threshold_kg or 15.0),
        "mismatch_alerts": mismatch_alerts,
        "active_notices": active_notices,
        "status_breakdown": {"not_taken": not_taken, "partial": partial, "full": full},
        "quota_analytics": {
            "total_pool": total_quota_pool,
            "collected": total_collected_pool,
            "remaining": total_remaining_pool,
            "bonus": total_bonus_pool,
            "carryover": total_carryover_pool
        },
        "category_counts": category_counts
    }

@app.get("/api/reports")
def get_reports(db: Session = Depends(get_db)):
    total_beneficiaries = db.query(models.Beneficiary).count()
    all_txns = db.query(models.Transaction).all()
    
    total_transactions = len(all_txns)
    successful_txns = len([t for t in all_txns if t.status == models.TransactionStatus.COMPLETED.value])
    rejected_txns = len([t for t in all_txns if t.status == models.TransactionStatus.FAILED.value])
    
    total_quantity = sum(t.actual_quantity for t in all_txns if t.status == models.TransactionStatus.COMPLETED.value)
    
    average_quantity = (total_quantity / successful_txns) if successful_txns > 0 else 0
    
    return {
        "total_beneficiaries": total_beneficiaries,
        "total_transactions": total_transactions,
        "total_quantity_dispensed": total_quantity,
        "successful_transactions": successful_txns,
        "rejected_transactions": rejected_txns,
        "average_quantity_dispensed": average_quantity
    }

@app.get("/api/beneficiaries")
def get_beneficiaries(db: Session = Depends(get_db)):
    beneficiaries = db.query(models.Beneficiary).all()
    return [serialize_beneficiary(b) for b in beneficiaries]

class FamilyMemberInput(BaseModel):
    name: str
    relation: str = "Member"
    age: Optional[int] = None
    photo_url: Optional[str] = None
    photo_base64: Optional[str] = None

class BeneficiaryCreateUpdate(BaseModel):
    beneficiary_id: str
    name: str
    family_members: int
    monthly_entitlement: float
    bonus_quantity: Optional[float] = 0.0
    bonus_reason: Optional[str] = None
    collected_quantity: float
    carryover_quantity: Optional[float] = 0.0
    preferred_monthly_limit: Optional[float] = None
    card_category: Optional[str] = "PHH"
    phone_number: Optional[str] = None
    address: Optional[str] = None
    status: str
    photo_base64: Optional[str] = None
    members: Optional[List[FamilyMemberInput]] = None

def _sync_household_members(db: Session, beneficiary: models.Beneficiary, members_input: List[FamilyMemberInput]):
    """Replace household members list cleanly while preserving/saving member face photos and DB photo_data."""
    existing_data_by_url = {
        m.photo_url: getattr(m, "photo_data", None)
        for m in db.query(models.FamilyMember).filter(models.FamilyMember.beneficiary_id == beneficiary.beneficiary_id).all()
        if getattr(m, "photo_data", None)
    }
    db.query(models.FamilyMember).filter(
        models.FamilyMember.beneficiary_id == beneficiary.beneficiary_id
    ).delete()
    for idx, m in enumerate(members_input):
        m_name = (m.name or "").strip()
        if not m_name:
            continue
        photo_url = m.photo_url
        photo_data = existing_data_by_url.get(photo_url) if photo_url else None
        if photo_url and photo_url.startswith("data:image/"):
            photo_data = photo_url
            saved_url, saved_data = save_registered_face_with_data(
                beneficiary.beneficiary_id,
                photo_url,
                filename_override=f"{beneficiary.beneficiary_id}_member_{idx + 1}.jpg"
            )
            if saved_url:
                photo_url = saved_url
                photo_data = saved_data or photo_data
        if m.photo_base64:
            saved_url, saved_data = save_registered_face_with_data(
                beneficiary.beneficiary_id,
                m.photo_base64,
                filename_override=f"{beneficiary.beneficiary_id}_member_{idx + 1}.jpg"
            )
            if saved_url:
                photo_url = saved_url
                photo_data = saved_data
        db.add(models.FamilyMember(
            beneficiary_id=beneficiary.beneficiary_id,
            name=m_name,
            relation=m.relation or "Member",
            age=m.age,
            photo_url=photo_url,
            photo_data=photo_data
        ))

@app.post("/api/beneficiaries")
def create_beneficiary(req: BeneficiaryCreateUpdate, db: Session = Depends(get_db)):
    existing = db.query(models.Beneficiary).filter(models.Beneficiary.beneficiary_id == req.beneficiary_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Beneficiary ID already exists")
        
    photo_url, photo_data = save_registered_face_with_data(req.beneficiary_id, req.photo_base64) if req.photo_base64 else (None, None)
    member_count = max(req.family_members, len(req.members or []))
    
    new_b = models.Beneficiary(
        beneficiary_id=req.beneficiary_id,
        name=req.name,
        family_members=member_count,
        monthly_entitlement=req.monthly_entitlement,
        bonus_quantity=req.bonus_quantity or 0.0,
        bonus_reason=req.bonus_reason,
        carryover_quantity=req.carryover_quantity or 0.0,
        collected_quantity=req.collected_quantity,
        preferred_monthly_limit=req.preferred_monthly_limit,
        current_month_label=datetime.now().strftime("%Y-%m"),
        card_category=req.card_category or "PHH",
        phone_number=req.phone_number,
        address=req.address,
        status=req.status,
        photo_url=photo_url,
        photo_data=photo_data
    )
    db.add(new_b)
    db.flush()
    if req.members is not None:
        _sync_household_members(db, new_b, req.members)
    db.commit()
    return {"message": "Created successfully"}

@app.put("/api/beneficiaries/{id}")
def update_beneficiary(id: int, req: BeneficiaryCreateUpdate, db: Session = Depends(get_db)):
    b = db.query(models.Beneficiary).filter(models.Beneficiary.id == id).first()
    if not b:
        raise HTTPException(status_code=404, detail="Not found")
        
    b.beneficiary_id = req.beneficiary_id
    b.name = req.name
    b.family_members = max(req.family_members, len(req.members or [])) if req.members is not None else req.family_members
    b.monthly_entitlement = req.monthly_entitlement
    b.bonus_quantity = req.bonus_quantity if req.bonus_quantity is not None else (b.bonus_quantity or 0.0)
    b.bonus_reason = req.bonus_reason
    b.carryover_quantity = req.carryover_quantity if req.carryover_quantity is not None else (b.carryover_quantity or 0.0)
    b.collected_quantity = req.collected_quantity
    if req.preferred_monthly_limit is not None:
        b.preferred_monthly_limit = req.preferred_monthly_limit
    b.card_category = req.card_category or b.card_category or "PHH"
    b.phone_number = req.phone_number
    b.address = req.address
    b.status = req.status
    
    if req.photo_base64:
        saved_url, saved_data = save_registered_face_with_data(b.beneficiary_id, req.photo_base64)
        if saved_url:
            b.photo_url = saved_url
            b.photo_data = saved_data

    if req.members is not None:
        _sync_household_members(db, b, req.members)
            
    db.commit()
    return {"message": "Updated successfully"}

@app.patch("/api/admin/beneficiaries/{id}/status")
def toggle_beneficiary_status(id: int, db: Session = Depends(get_db)):
    b = db.query(models.Beneficiary).filter(models.Beneficiary.id == id).first()
    if not b:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    b.status = (
        models.BeneficiaryStatus.INACTIVE.value
        if b.status == models.BeneficiaryStatus.ACTIVE.value
        else models.BeneficiaryStatus.ACTIVE.value
    )
    db.commit()
    return {"status": b.status, "message": f"{b.name} is now {b.status}"}

@app.delete("/api/beneficiaries/{id}")
def delete_beneficiary(id: int, db: Session = Depends(get_db)):
    b = db.query(models.Beneficiary).filter(models.Beneficiary.id == id).first()
    if not b:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    ben_code = b.beneficiary_id
    db.query(models.FamilyMember).filter(models.FamilyMember.beneficiary_id == ben_code).delete()
    db.query(models.QuotaLedger).filter(models.QuotaLedger.beneficiary_id == ben_code).delete()
    db.query(models.DispenseJob).filter(models.DispenseJob.beneficiary_id == ben_code).delete()
    db.query(models.Transaction).filter(models.Transaction.beneficiary_id == ben_code).delete()
    db.delete(b)
    db.commit()
    return {"message": f"Beneficiary {ben_code} deleted successfully"}

# --- Government Bulk Operations, Announcements, Stock & Audit APIs ---

class BulkQuotaRequest(BaseModel):
    action: str  # "add_bonus", "set_base", "per_member_base"
    amount_kg: float
    reason: Optional[str] = "Government Quota Revision"
    target_category: str = "ALL"  # ALL, AAY, PHH, BPL, APL
    create_announcement: bool = True

@app.post("/api/admin/bulk-quota")
def apply_bulk_quota(req: BulkQuotaRequest, db: Session = Depends(get_db)):
    if req.amount_kg < 0:
        raise HTTPException(status_code=400, detail="Amount cannot be negative")

    query = db.query(models.Beneficiary).filter(models.Beneficiary.status == models.BeneficiaryStatus.ACTIVE.value)
    if req.target_category != "ALL":
        query = query.filter(models.Beneficiary.card_category == req.target_category)

    targets = query.all()
    if not targets:
        raise HTTPException(status_code=404, detail="No active beneficiaries match the selected category")

    for b in targets:
        if req.action == "add_bonus":
            b.bonus_quantity = round((b.bonus_quantity or 0.0) + req.amount_kg, 3)
            b.bonus_reason = req.reason or "Special Govt Bonus"
        elif req.action == "set_base":
            b.monthly_entitlement = round(req.amount_kg, 3)
        elif req.action == "per_member_base":
            members_n = max(1, b.family_members or 1)
            b.monthly_entitlement = round(req.amount_kg * members_n, 3)
        else:
            raise HTTPException(status_code=400, detail="Unsupported bulk action")

    if req.create_announcement:
        cat_label = "All Ration Card Holders" if req.target_category == "ALL" else f"{req.target_category} Card Holders"
        if req.action == "add_bonus":
            msg = f"Government has granted +{req.amount_kg:.2f} KG extra bonus ration ({req.reason or 'Special Allocation'}) to {cat_label}. Your Citizen Portal quota has been updated automatically."
        elif req.action == "set_base":
            msg = f"Monthly entitlement revised to {req.amount_kg:.2f} KG ({req.reason or 'Govt Order'}) for {cat_label}."
        else:
            msg = f"Entitlement updated to {req.amount_kg:.2f} KG per family member ({req.reason or 'NFSA Update'}) for {cat_label}."

        db.add(models.GovtAnnouncement(
            title=req.reason or "Government Quota Update",
            message=msg,
            badge_type="BONUS" if req.action == "add_bonus" else "INFO",
            target_category=req.target_category,
            is_active=True
        ))

    db.commit()
    return {
        "message": f"Updated {len(targets)} beneficiaries ({req.target_category}) successfully.",
        "updated_count": len(targets)
    }

class AnnouncementCreate(BaseModel):
    title: str
    message: str
    badge_type: str = "INFO"  # BONUS, ALERT, INFO
    target_category: str = "ALL"

@app.get("/api/announcements")
def get_public_announcements(category: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(models.GovtAnnouncement).filter(models.GovtAnnouncement.is_active == True)
    rows = q.order_by(models.GovtAnnouncement.created_at.desc()).all()
    if category:
        rows = [r for r in rows if r.target_category in ("ALL", category)]
    return [{
        "id": r.id,
        "title": r.title,
        "message": r.message,
        "badge_type": r.badge_type,
        "target_category": r.target_category,
        "created_at": r.created_at.isoformat()
    } for r in rows]

@app.get("/api/admin/announcements")
def get_all_announcements(db: Session = Depends(get_db)):
    rows = db.query(models.GovtAnnouncement).order_by(models.GovtAnnouncement.created_at.desc()).all()
    return [{
        "id": r.id,
        "title": r.title,
        "message": r.message,
        "badge_type": r.badge_type,
        "target_category": r.target_category,
        "is_active": r.is_active,
        "created_at": r.created_at.isoformat()
    } for r in rows]

@app.post("/api/admin/announcements")
def create_announcement(req: AnnouncementCreate, db: Session = Depends(get_db)):
    ann = models.GovtAnnouncement(
        title=req.title.strip(),
        message=req.message.strip(),
        badge_type=req.badge_type,
        target_category=req.target_category,
        is_active=True
    )
    db.add(ann)
    db.commit()
    return {"message": "Announcement published successfully"}

@app.patch("/api/admin/announcements/{id}/toggle")
def toggle_announcement(id: int, db: Session = Depends(get_db)):
    ann = db.query(models.GovtAnnouncement).filter(models.GovtAnnouncement.id == id).first()
    if not ann:
        raise HTTPException(status_code=404, detail="Not found")
    ann.is_active = not ann.is_active
    db.commit()
    return {"is_active": ann.is_active}

@app.delete("/api/admin/announcements/{id}")
def delete_announcement(id: int, db: Session = Depends(get_db)):
    ann = db.query(models.GovtAnnouncement).filter(models.GovtAnnouncement.id == id).first()
    if not ann:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(ann)
    db.commit()
    return {"message": "Deleted announcement"}

# --- Two-Stage Supply Chain Stock Reconciliation, Dealer Portal & Govt Verification ---

class StockRefillRequest(BaseModel):
    added_kg: float
    supplier_note: Optional[str] = "Refill from Shop Reserve"
    dealer_shop_id: Optional[str] = None

class DealerHopperRequest(BaseModel):
    dealer_shop_id: Optional[str] = None

class GovtIssueStockRequest(BaseModel):
    issued_kg: float
    dealer_shop_id: Optional[str] = None
    challan_no: Optional[str] = "FCI-CHALLAN-01"
    notes: Optional[str] = "Government FCI Dispatch"

class StockConfigRequest(BaseModel):
    machine_capacity_kg: float
    low_stock_threshold_kg: float
    dealer_name: Optional[str] = None
    dealer_shop_id: Optional[str] = None

class DealerCreateRequest(BaseModel):
    shop_id: str
    name: str
    email: str
    password: str
    phone: Optional[str] = ""
    address: Optional[str] = ""
    machine_id: Optional[str] = "ESP32_01"
    supplied_kg: Optional[float] = 0.0
    status: Optional[str] = "Active"

class DealerUpdateRequest(BaseModel):
    shop_id: Optional[str] = None
    name: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    machine_id: Optional[str] = None
    status: Optional[str] = None

class VerifyDealerEntryRequest(BaseModel):
    decision: str  # VERIFIED or REJECTED / FLAGGED
    admin_notes: Optional[str] = None

class DealerActionCreateRequest(BaseModel):
    action_type: str  # MAINTENANCE, TARE_CALIBRATION, CLEANING, ISSUE_REPORT
    description: str
    dealer_shop_id: Optional[str] = None

def serialize_dealer(d: models.Dealer) -> dict:
    return {
        "id": d.id,
        "shop_id": d.shop_id,
        "name": d.name,
        "email": d.email,
        "phone": d.phone or "",
        "address": d.address or "",
        "machine_id": d.machine_id or "ESP32_01",
        "supplied_kg": round(d.supplied_kg or 0.0, 3),
        "filled_kg": round(d.filled_kg or 0.0, 3),
        "reserve_kg": d.reserve_kg,
        "status": d.status or "Active",
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }

def _sync_settings_from_dealers(db: Session, settings: models.MachineSettings):
    """Keep global Govt Issued & Shop Reserve totals synchronized with all Dealer ledgers."""
    dealers = db.query(models.Dealer).all()
    if dealers:
        settings.govt_issued_total_kg = round(sum(d.supplied_kg or 0.0 for d in dealers), 3)
        settings.dealer_reserve_kg = round(sum(d.reserve_kg for d in dealers), 3)

def _get_dealer_by_shop_or_default(db: Session, shop_id: Optional[str], settings: Optional[models.MachineSettings] = None) -> Optional[models.Dealer]:
    """Resolve Dealer by explicit shop_id, active machine settings, or fallback to first dealer."""
    ensure_default_dealer_account(db)
    if shop_id and shop_id.strip():
        dealer = db.query(models.Dealer).filter(func.upper(models.Dealer.shop_id) == shop_id.strip().upper()).first()
        if dealer:
            return dealer
    if settings and settings.dealer_shop_id:
        dealer = db.query(models.Dealer).filter(func.upper(models.Dealer.shop_id) == settings.dealer_shop_id.strip().upper()).first()
        if dealer:
            return dealer
    return db.query(models.Dealer).order_by(models.Dealer.id.asc()).first()

def _build_reconciliation_payload(db: Session, active_dealer: Optional[models.Dealer] = None) -> dict:
    ensure_default_dealer_account(db)
    settings = get_machine_settings(db)
    dealers = db.query(models.Dealer).order_by(models.Dealer.id.asc()).all()
    _sync_settings_from_dealers(db, settings)

    cap = round(settings.machine_capacity_kg or 50.0, 3)
    hopper = round(settings.hopper_stock_kg or 0.0, 3)
    reserve = round(settings.dealer_reserve_kg or 0.0, 3)
    govt_issued = round(settings.govt_issued_total_kg or 0.0, 3)
    machine_output = round(settings.total_dispensed_stock_kg or 0.0, 3)
    threshold = round(settings.low_stock_threshold_kg or 10.0, 3)

    accounted_total = round(reserve + hopper + machine_output, 3)
    variance = round(accounted_total - govt_issued, 3)

    refills = db.query(models.StockRefillLog).order_by(models.StockRefillLog.created_at.desc()).all()
    govt_issues = db.query(models.GovtStockIssue).order_by(models.GovtStockIssue.created_at.desc()).all()
    actions = db.query(models.DealerActionLog).order_by(models.DealerActionLog.created_at.desc()).all()
    notifications = db.query(models.DealerNotification).order_by(models.DealerNotification.created_at.desc()).limit(30).all()

    dealer_ctx = active_dealer or _get_dealer_by_shop_or_default(db, None, settings)
    dealer_name_map = {d.shop_id.upper(): d.name for d in dealers}

    return {
        "dealer_name": dealer_ctx.name if dealer_ctx else (settings.dealer_name or "Vikram Singh"),
        "dealer_shop_id": dealer_ctx.shop_id if dealer_ctx else (settings.dealer_shop_id or "FPS-JH-01"),
        "dealer_supplied_kg": round(dealer_ctx.supplied_kg or 0.0, 3) if dealer_ctx else govt_issued,
        "dealer_filled_kg": round(dealer_ctx.filled_kg or 0.0, 3) if dealer_ctx else 0.0,
        "active_dealer_reserve_kg": dealer_ctx.reserve_kg if dealer_ctx else reserve,
        "hopper_unlocked": bool(settings.hopper_unlocked),
        "machine_capacity_kg": cap,
        "hopper_stock_kg": hopper,
        "free_space_kg": round(max(0.0, cap - hopper), 3),
        "dealer_reserve_kg": reserve,
        "govt_issued_total_kg": govt_issued,
        "total_dispensed_kg": machine_output,
        "accounted_total_kg": accounted_total,
        "variance_kg": variance,
        "reconciled": abs(variance) < 0.05,
        "low_stock_threshold_kg": threshold,
        "is_low_stock": hopper <= threshold,
        "is_out_of_stock": hopper <= 0,
        "pending_refills_count": sum(1 for r in refills if (r.verification_status or "PENDING") == "PENDING"),
        "pending_actions_count": sum(1 for a in actions if (a.verification_status or "PENDING") == "PENDING"),
        "dealers": [serialize_dealer(d) for d in dealers],
        "govt_issues": [{
            "id": g.id,
            "issued_kg": g.issued_kg,
            "dealer_shop_id": g.dealer_shop_id,
            "dealer_name": g.dealer_name or dealer_name_map.get((g.dealer_shop_id or "").upper(), "Vikram Singh"),
            "challan_no": g.challan_no,
            "notes": g.notes,
            "created_at": g.created_at.isoformat()
        } for g in govt_issues],
        "refills": [{
            "id": r.id,
            "added_kg": r.added_kg,
            "previous_stock": r.previous_stock,
            "new_stock": r.new_stock,
            "supplier_note": r.supplier_note,
            "dealer_name": r.dealer_name or settings.dealer_name or "Vikram Singh",
            "dealer_shop_id": r.dealer_shop_id or settings.dealer_shop_id or "FPS-JH-01",
            "verification_status": r.verification_status or "PENDING",
            "admin_notes": r.admin_notes,
            "verified_at": r.verified_at.isoformat() if r.verified_at else None,
            "created_at": r.created_at.isoformat()
        } for r in refills],
        "dealer_actions": [{
            "id": a.id,
            "dealer_shop_id": a.dealer_shop_id,
            "dealer_name": a.dealer_name,
            "action_type": a.action_type,
            "description": a.description,
            "verification_status": a.verification_status,
            "admin_notes": a.admin_notes,
            "verified_at": a.verified_at.isoformat() if a.verified_at else None,
            "created_at": a.created_at.isoformat()
        } for a in actions],
        "notifications": [{
            "id": n.id,
            "alert_type": n.alert_type,
            "title": n.title,
            "message": n.message,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat()
        } for n in notifications]
    }

@app.get("/api/admin/stock")
def get_stock_status(db: Session = Depends(get_db)):
    return _build_reconciliation_payload(db)

@app.get("/api/admin/dealers")
def list_dealers(db: Session = Depends(get_db)):
    ensure_default_dealer_account(db)
    dealers = db.query(models.Dealer).order_by(models.Dealer.id.asc()).all()
    return [serialize_dealer(d) for d in dealers]

@app.post("/api/admin/dealers")
def create_dealer(req: DealerCreateRequest, db: Session = Depends(get_db)):
    import bcrypt as _bcrypt
    shop_id = req.shop_id.strip().upper()
    name = req.name.strip()
    email = req.email.strip().lower()
    if not shop_id or not name or not email or not req.password:
        raise HTTPException(status_code=400, detail="Shop ID, Name, Email, and Password are required.")
    if db.query(models.Dealer).filter(func.upper(models.Dealer.shop_id) == shop_id).first():
        raise HTTPException(status_code=400, detail=f"Dealer with Shop ID '{shop_id}' already exists.")
    if db.query(models.Dealer).filter(func.lower(models.Dealer.email) == email).first():
        raise HTTPException(status_code=400, detail=f"Dealer with Email '{email}' already exists.")

    supplied = round(max(0.0, req.supplied_kg or 0.0), 3)
    pw_hash = _bcrypt.hashpw(req.password.encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")
    dealer = models.Dealer(
        shop_id=shop_id,
        name=name,
        email=email,
        password_hash=pw_hash,
        phone=(req.phone or "").strip(),
        address=(req.address or "").strip(),
        machine_id=(req.machine_id or "ESP32_01").strip(),
        supplied_kg=supplied,
        filled_kg=0.0,
        status=req.status or "Active"
    )
    db.add(dealer)
    if supplied > 0:
        db.add(models.GovtStockIssue(
            issued_kg=supplied,
            dealer_shop_id=shop_id,
            dealer_name=name,
            challan_no="FCI-OPENING",
            notes="Initial Government Supply on Dealer Registration"
        ))
        db.add(models.DealerNotification(
            dealer_shop_id=shop_id,
            alert_type="GOVT_STOCK_ISSUED",
            title=f"Initial Govt Stock Assigned: +{supplied:.2f} KG",
            message=f"Government allocated {supplied:.2f} KG to {name} ({shop_id})."
        ))
    db.flush()
    settings = get_machine_settings(db)
    _sync_settings_from_dealers(db, settings)
    db.commit()
    db.refresh(dealer)
    return {"message": f"Dealer {name} ({shop_id}) created successfully.", "dealer": serialize_dealer(dealer)}

@app.put("/api/admin/dealers/{id}")
def update_dealer(id: int, req: DealerUpdateRequest, db: Session = Depends(get_db)):
    import bcrypt as _bcrypt
    dealer = db.query(models.Dealer).filter(models.Dealer.id == id).first()
    if not dealer:
        raise HTTPException(status_code=404, detail="Dealer not found")

    old_shop_id = dealer.shop_id
    if req.shop_id and req.shop_id.strip():
        new_shop = req.shop_id.strip().upper()
        dup = db.query(models.Dealer).filter(func.upper(models.Dealer.shop_id) == new_shop, models.Dealer.id != id).first()
        if dup:
            raise HTTPException(status_code=400, detail=f"Shop ID '{new_shop}' is already used by another dealer.")
        dealer.shop_id = new_shop
    if req.email and req.email.strip():
        new_email = req.email.strip().lower()
        dup_e = db.query(models.Dealer).filter(func.lower(models.Dealer.email) == new_email, models.Dealer.id != id).first()
        if dup_e:
            raise HTTPException(status_code=400, detail=f"Email '{new_email}' is already used by another dealer.")
        dealer.email = new_email
    if req.name and req.name.strip():
        dealer.name = req.name.strip()
    if req.phone is not None:
        dealer.phone = req.phone.strip()
    if req.address is not None:
        dealer.address = req.address.strip()
    if req.machine_id is not None and req.machine_id.strip():
        dealer.machine_id = req.machine_id.strip()
    if req.status in ("Active", "Suspended"):
        dealer.status = req.status
    if req.password and req.password.strip():
        dealer.password_hash = _bcrypt.hashpw(req.password.strip().encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")

    # Keep historical linked ledger records synced if shop_id or name changed
    if dealer.shop_id != old_shop_id:
        db.query(models.GovtStockIssue).filter(models.GovtStockIssue.dealer_shop_id == old_shop_id).update(
            {"dealer_shop_id": dealer.shop_id, "dealer_name": dealer.name}, synchronize_session=False
        )
        db.query(models.StockRefillLog).filter(models.StockRefillLog.dealer_shop_id == old_shop_id).update(
            {"dealer_shop_id": dealer.shop_id, "dealer_name": dealer.name}, synchronize_session=False
        )
        db.query(models.DealerActionLog).filter(models.DealerActionLog.dealer_shop_id == old_shop_id).update(
            {"dealer_shop_id": dealer.shop_id, "dealer_name": dealer.name}, synchronize_session=False
        )

    settings = get_machine_settings(db)
    if (settings.dealer_shop_id or "").upper() == old_shop_id.upper():
        settings.dealer_shop_id = dealer.shop_id
        settings.dealer_name = dealer.name
    _sync_settings_from_dealers(db, settings)
    db.commit()
    db.refresh(dealer)
    return {"message": f"Updated dealer {dealer.name} ({dealer.shop_id}).", "dealer": serialize_dealer(dealer)}

@app.delete("/api/admin/dealers/{id}")
def delete_dealer(id: int, db: Session = Depends(get_db)):
    dealer = db.query(models.Dealer).filter(models.Dealer.id == id).first()
    if not dealer:
        raise HTTPException(status_code=404, detail="Dealer not found")
    if db.query(models.Dealer).count() <= 1:
        raise HTTPException(status_code=400, detail="Cannot delete the last remaining active dealer.")
    deleted_shop = dealer.shop_id
    db.delete(dealer)
    db.flush()
    settings = get_machine_settings(db)
    if (settings.dealer_shop_id or "").upper() == deleted_shop.upper():
        fallback = db.query(models.Dealer).order_by(models.Dealer.id.asc()).first()
        if fallback:
            settings.dealer_shop_id = fallback.shop_id
            settings.dealer_name = fallback.name
    _sync_settings_from_dealers(db, settings)
    db.commit()
    return {"message": f"Deleted dealer {deleted_shop}."}

@app.post("/api/admin/stock/issue-to-dealer")
def issue_stock_to_dealer(req: GovtIssueStockRequest, db: Session = Depends(get_db)):
    if req.issued_kg <= 0:
        raise HTTPException(status_code=400, detail="Issued quantity must be greater than 0 KG")
    settings = get_machine_settings(db)
    dealer = _get_dealer_by_shop_or_default(db, req.dealer_shop_id, settings)
    if not dealer:
        raise HTTPException(status_code=404, detail="Target dealer not found. Register a dealer first.")

    dealer.supplied_kg = round((dealer.supplied_kg or 0.0) + req.issued_kg, 3)
    db.flush()
    _sync_settings_from_dealers(db, settings)

    db.add(models.GovtStockIssue(
        issued_kg=round(req.issued_kg, 3),
        dealer_shop_id=dealer.shop_id,
        dealer_name=dealer.name,
        challan_no=req.challan_no or "FCI-CHALLAN",
        notes=req.notes or "Govt Allocation"
    ))
    db.add(models.DealerNotification(
        dealer_shop_id=dealer.shop_id,
        alert_type="GOVT_STOCK_ISSUED",
        title=f"New Govt Stock Received: +{req.issued_kg:.2f} KG",
        message=f"Government issued {req.issued_kg:.2f} KG (Challan: {req.challan_no or 'N/A'}) to {dealer.name} ({dealer.shop_id}). Dealer Reserve: {dealer.reserve_kg:.2f} KG."
    ))
    db.commit()
    return {
        "message": f"Issued +{req.issued_kg:.2f} KG to {dealer.name} ({dealer.shop_id}). Dealer Reserve is now {dealer.reserve_kg:.2f} KG.",
        "dealer_shop_id": dealer.shop_id,
        "dealer_name": dealer.name,
        "dealer_supplied_kg": dealer.supplied_kg,
        "dealer_reserve_kg": dealer.reserve_kg,
        "govt_issued_total_kg": settings.govt_issued_total_kg
    }

@app.post("/api/admin/stock/config")
def update_stock_config(req: StockConfigRequest, db: Session = Depends(get_db)):
    if req.machine_capacity_kg <= 0:
        raise HTTPException(status_code=400, detail="Machine capacity must be greater than 0 KG")
    if req.low_stock_threshold_kg < 0:
        raise HTTPException(status_code=400, detail="Low stock threshold cannot be negative")
    settings = get_machine_settings(db)
    settings.machine_capacity_kg = round(req.machine_capacity_kg, 3)
    settings.low_stock_threshold_kg = round(req.low_stock_threshold_kg, 3)
    if req.dealer_name:
        settings.dealer_name = req.dealer_name.strip()
    if req.dealer_shop_id:
        settings.dealer_shop_id = req.dealer_shop_id.strip().upper()
    create_dealer_alert_if_needed(db, settings)
    db.commit()
    return {"message": f"Updated capacity to {settings.machine_capacity_kg:.2f} KG and low-stock alert threshold to {settings.low_stock_threshold_kg:.2f} KG."}

@app.patch("/api/admin/dealer/refills/{id}/verify")
def verify_dealer_refill(id: int, req: VerifyDealerEntryRequest, db: Session = Depends(get_db)):
    refill = db.query(models.StockRefillLog).filter(models.StockRefillLog.id == id).first()
    if not refill:
        raise HTTPException(status_code=404, detail="Refill record not found")

    decision = req.decision.upper()
    if decision not in ("VERIFIED", "REJECTED"):
        raise HTTPException(status_code=400, detail="Decision must be VERIFIED or REJECTED")

    settings = get_machine_settings(db)
    prev_status = refill.verification_status or "PENDING"

    if decision == "REJECTED" and prev_status != "REJECTED":
        # Reverse unverified refill from machine container without crediting dealer reserve -> exposes variance/shortage!
        settings.hopper_stock_kg = round(max(0.0, (settings.hopper_stock_kg or 0.0) - refill.added_kg), 3)
        db.add(models.DealerNotification(
            dealer_shop_id=refill.dealer_shop_id or "FPS-JH-01",
            alert_type="ADMIN_VERIFICATION",
            title=f"Refill #{refill.id} REJECTED by Govt Admin",
            message=f"Your logged refill of +{refill.added_kg:.2f} KG was rejected and reversed ({req.admin_notes or 'Physical verification mismatch'})."
        ))
    elif decision == "VERIFIED" and prev_status != "VERIFIED":
        db.add(models.DealerNotification(
            dealer_shop_id=refill.dealer_shop_id or "FPS-JH-01",
            alert_type="ADMIN_VERIFICATION",
            title=f"Refill #{refill.id} Verified by Govt Admin",
            message=f"Your container refill of +{refill.added_kg:.2f} KG has been verified."
        ))

    refill.verification_status = decision
    refill.admin_notes = req.admin_notes
    refill.verified_at = datetime.utcnow()
    db.commit()
    return {"message": f"Refill #{id} marked {decision}.", "verification_status": decision}

@app.patch("/api/admin/dealer/actions/{id}/verify")
def verify_dealer_action(id: int, req: VerifyDealerEntryRequest, db: Session = Depends(get_db)):
    act = db.query(models.DealerActionLog).filter(models.DealerActionLog.id == id).first()
    if not act:
        raise HTTPException(status_code=404, detail="Dealer action not found")
    decision = req.decision.upper()
    if decision not in ("VERIFIED", "FLAGGED"):
        raise HTTPException(status_code=400, detail="Decision must be VERIFIED or FLAGGED")
    act.verification_status = decision
    act.admin_notes = req.admin_notes
    act.verified_at = datetime.utcnow()
    db.commit()
    return {"message": f"Dealer action #{id} marked {decision}."}

@app.post("/api/admin/stock/refill")
def refill_hopper_stock(req: StockRefillRequest, db: Session = Depends(get_db)):
    """Direct admin emergency refill (issues to primary/selected dealer & loads container within capacity)."""
    if req.added_kg <= 0:
        raise HTTPException(status_code=400, detail="Refill amount must be greater than 0 KG")
    settings = get_machine_settings(db)
    dealer = _get_dealer_by_shop_or_default(db, req.dealer_shop_id, settings)
    cap = round(settings.machine_capacity_kg or 50.0, 3)
    prev = round(settings.hopper_stock_kg or 0.0, 3)
    if prev + req.added_kg > cap + 1e-6:
        raise HTTPException(status_code=400, detail=f"Exceeds machine capacity ({cap:.2f} KG). Max space left: {max(0.0, cap - prev):.2f} KG")

    new_val = round(prev + req.added_kg, 3)
    settings.hopper_stock_kg = new_val
    settings.total_loaded_kg = round((settings.total_loaded_kg or 0.0) + req.added_kg, 3)
    if dealer:
        dealer.supplied_kg = round((dealer.supplied_kg or 0.0) + req.added_kg, 3)
        dealer.filled_kg = round((dealer.filled_kg or 0.0) + req.added_kg, 3)
        db.add(models.GovtStockIssue(
            issued_kg=round(req.added_kg, 3),
            dealer_shop_id=dealer.shop_id,
            dealer_name=dealer.name,
            challan_no="GOVT-DIRECT-FILL",
            notes=req.supplier_note or "Admin Direct Hopper Refill"
        ))
        db.flush()
        _sync_settings_from_dealers(db, settings)
    else:
        settings.govt_issued_total_kg = round((settings.govt_issued_total_kg or 0.0) + req.added_kg, 3)

    db.add(models.StockRefillLog(
        added_kg=round(req.added_kg, 3),
        previous_stock=prev,
        new_stock=new_val,
        supplier_note=req.supplier_note or "Admin Direct Refill",
        dealer_name=dealer.name if dealer else (settings.dealer_name or "Vikram Singh"),
        dealer_shop_id=dealer.shop_id if dealer else (settings.dealer_shop_id or "FPS-JH-01"),
        verification_status="VERIFIED",
        verified_at=datetime.utcnow()
    ))
    db.commit()
    return {"message": f"Added +{req.added_kg:.2f} KG to machine container (Total: {new_val:.2f} KG)", "hopper_stock_kg": new_val}

# --- Dealer Portal Endpoints (/dealer) ---

@app.post("/api/dealer/login")
def dealer_login(req: LoginRequest, db: Session = Depends(get_db)):
    ensure_default_dealer_account(db)
    settings = get_machine_settings(db)
    ident = req.email.strip()

    # Authenticate against linked Dealer directory by Shop ID or Email
    dealer = db.query(models.Dealer).filter(
        (func.upper(models.Dealer.shop_id) == ident.upper()) |
        (func.lower(models.Dealer.email) == ident.lower())
    ).first()

    if not dealer or not bcrypt.checkpw(req.password.encode("utf-8"), dealer.password_hash.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid Dealer ID or Password")
    if (dealer.status or "Active").lower() != "active":
        raise HTTPException(status_code=403, detail=f"Dealer account {dealer.shop_id} is currently Suspended by Govt Admin.")

    settings.dealer_shop_id = dealer.shop_id
    settings.dealer_name = dealer.name
    db.commit()

    return {
        "token": f"dealer_token_{dealer.shop_id}",
        "role": "dealer",
        "dealer_name": dealer.name,
        "dealer_shop_id": dealer.shop_id,
        "machine_id": dealer.machine_id,
        "supplied_kg": round(dealer.supplied_kg or 0.0, 3),
        "filled_kg": round(dealer.filled_kg or 0.0, 3),
        "reserve_kg": dealer.reserve_kg
    }

@app.post("/api/dealer/hopper/unlock")
def unlock_dealer_hopper(req: Optional[DealerHopperRequest] = None, db: Session = Depends(get_db)):
    settings = get_machine_settings(db)
    dealer = _get_dealer_by_shop_or_default(db, req.dealer_shop_id if req else None, settings)
    settings.hopper_unlocked = True
    if dealer:
        settings.dealer_shop_id = dealer.shop_id
        settings.dealer_name = dealer.name
    db.add(models.DealerActionLog(
        dealer_shop_id=dealer.shop_id if dealer else (settings.dealer_shop_id or "FPS-JH-01"),
        dealer_name=dealer.name if dealer else (settings.dealer_name or "Vikram Singh"),
        action_type="HOPPER_UNLOCK",
        description="Dealer unlocked machine hopper to fill grain",
        verification_status="PENDING"
    ))
    db.commit()
    return {"hopper_unlocked": True, "message": "Hopper UNLOCKED. Pour grain and enter quantity."}

@app.post("/api/dealer/hopper/lock")
def lock_dealer_hopper(req: Optional[DealerHopperRequest] = None, db: Session = Depends(get_db)):
    settings = get_machine_settings(db)
    dealer = _get_dealer_by_shop_or_default(db, req.dealer_shop_id if req else None, settings)
    if dealer:
        settings.dealer_shop_id = dealer.shop_id
        settings.dealer_name = dealer.name
    settings.hopper_unlocked = False
    db.commit()
    return {"hopper_unlocked": False, "message": "Hopper LOCKED."}

@app.get("/api/dealer/overview")
def get_dealer_overview(shop_id: Optional[str] = None, db: Session = Depends(get_db)):
    settings = get_machine_settings(db)
    dealer = _get_dealer_by_shop_or_default(db, shop_id, settings)
    data = _build_reconciliation_payload(db, active_dealer=dealer)
    # Expose the active dealer's own reserve so the dealer only fills from their own Govt supply
    if dealer:
        data["dealer_reserve_kg"] = dealer.reserve_kg
    machine_info = get_machine_status(db)
    diagnostics = get_hardware_diagnostics()
    txns = db.query(models.Transaction).order_by(models.Transaction.created_at.desc()).limit(25).all()
    unread_alerts = [n for n in data["notifications"] if not n["is_read"]]
    data.update({
        "machine": machine_info,
        "diagnostics": diagnostics,
        "unread_alerts_count": len(unread_alerts),
        "recent_transactions": [{
            "transaction_id": t.transaction_id,
            "target_quantity": round(t.target_quantity, 3),
            "actual_quantity": round(t.actual_quantity, 3),
            "status": t.status,
            "created_at": t.created_at.isoformat()
        } for t in txns]
    })
    return data

@app.post("/api/dealer/refill")
def dealer_pour_refill(req: StockRefillRequest, db: Session = Depends(get_db)):
    if req.added_kg <= 0:
        raise HTTPException(status_code=400, detail="Refill amount must be greater than 0 KG.")
    settings = get_machine_settings(db)
    dealer = _get_dealer_by_shop_or_default(db, req.dealer_shop_id, settings)
    if not dealer:
        raise HTTPException(status_code=404, detail="Dealer account not found.")

    cap = round(settings.machine_capacity_kg or 50.0, 3)
    prev = round(settings.hopper_stock_kg or 0.0, 3)
    reserve = dealer.reserve_kg
    free_space = round(max(0.0, cap - prev), 3)

    if req.added_kg > reserve + 1e-6:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot pour {req.added_kg:.2f} KG — {dealer.name} ({dealer.shop_id}) only has {reserve:.2f} KG reserve left. Request Govt stock issuance first."
        )
    if req.added_kg > free_space + 1e-6:
        raise HTTPException(
            status_code=400,
            detail=f"Exceeds machine capacity ({cap:.2f} KG)! Available space in container is {free_space:.2f} KG."
        )

    new_val = round(prev + req.added_kg, 3)
    settings.hopper_stock_kg = new_val
    settings.total_loaded_kg = round((settings.total_loaded_kg or 0.0) + req.added_kg, 3)
    settings.hopper_unlocked = False
    settings.dealer_shop_id = dealer.shop_id
    settings.dealer_name = dealer.name

    dealer.filled_kg = round((dealer.filled_kg or 0.0) + req.added_kg, 3)
    db.flush()
    _sync_settings_from_dealers(db, settings)

    db.add(models.StockRefillLog(
        added_kg=round(req.added_kg, 3),
        previous_stock=prev,
        new_stock=new_val,
        supplier_note=req.supplier_note or "Dealer Pour-In from Reserve",
        dealer_name=dealer.name,
        dealer_shop_id=dealer.shop_id,
        verification_status="PENDING"
    ))

    # Automatically resolve active low/out-of-stock notifications once topped above threshold
    if new_val > (settings.low_stock_threshold_kg or 10.0):
        db.query(models.DealerNotification).filter(
            models.DealerNotification.alert_type.in_(["LOW_STOCK", "OUT_OF_STOCK"]),
            models.DealerNotification.is_read == False
        ).update({"is_read": True}, synchronize_session=False)

    db.commit()
    return {
        "message": f"{dealer.name} ({dealer.shop_id}) refilled +{req.added_kg:.2f} KG into Machine Hopper! Pending Govt Admin verification.",
        "hopper_stock_kg": new_val,
        "dealer_reserve_kg": dealer.reserve_kg,
        "dealer_filled_kg": dealer.filled_kg,
        "dealer_supplied_kg": dealer.supplied_kg
    }

@app.post("/api/dealer/actions")
def log_dealer_action(req: DealerActionCreateRequest, db: Session = Depends(get_db)):
    if not req.description.strip():
        raise HTTPException(status_code=400, detail="Action description is required.")
    settings = get_machine_settings(db)
    dealer = _get_dealer_by_shop_or_default(db, req.dealer_shop_id, settings)
    db.add(models.DealerActionLog(
        dealer_shop_id=dealer.shop_id if dealer else (settings.dealer_shop_id or "FPS-JH-01"),
        dealer_name=dealer.name if dealer else (settings.dealer_name or "Vikram Singh"),
        action_type=req.action_type,
        description=req.description.strip(),
        verification_status="PENDING"
    ))
    db.commit()
    return {"message": "Action logged and sent to Government Admin for verification."}

@app.post("/api/dealer/notifications/mark-read")
def mark_dealer_notifications_read(db: Session = Depends(get_db)):
    db.query(models.DealerNotification).filter(models.DealerNotification.is_read == False).update(
        {"is_read": True}, synchronize_session=False
    )
    db.commit()
    return {"message": "Notifications marked as read"}

# --- Biometric Security Audit Logs ---

@app.get("/api/admin/audit-logs")
def get_biometric_audit_logs(db: Session = Depends(get_db)):
    logs = db.query(models.BiometricAuditLog).order_by(models.BiometricAuditLog.created_at.desc()).limit(100).all()
    return {
        "total_checks": len(logs),
        "mismatch_count": sum(1 for l in logs if not l.matched),
        "matched_count": sum(1 for l in logs if l.matched),
        "logs": [{
            "id": l.id,
            "beneficiary_id": l.beneficiary_id,
            "attempted_name": l.attempted_name,
            "matched": l.matched,
            "confidence": l.confidence,
            "cos_sim": l.cos_sim,
            "matched_member_name": l.matched_member_name,
            "snapshot_url": l.snapshot_url,
            "snapshot_data": l.snapshot_data,
            "reason": l.reason,
            "created_at": l.created_at.isoformat()
        } for l in logs]
    }

# --- Remote Machine Lock, Mode Toggle & Emergency Abort ---

class MachineLockRequest(BaseModel):
    is_locked: bool
    lock_reason: Optional[str] = "Locked by Government Administrator"

@app.post("/api/admin/machine/lock")
def set_machine_lock(req: MachineLockRequest, db: Session = Depends(get_db)):
    global hardware_active_job
    settings = get_machine_settings(db)
    settings.is_locked = req.is_locked
    settings.lock_reason = req.lock_reason if req.is_locked else None
    if req.is_locked and hardware_active_job:
        hardware_active_job["status"] = "COMPLETED"
    db.commit()
    return {
        "is_locked": settings.is_locked,
        "lock_reason": settings.lock_reason,
        "message": "Machine LOCKED remotely." if settings.is_locked else "Machine UNLOCKED and ready for service."
    }

class MachineModeRequest(BaseModel):
    hardware_mode: bool

@app.post("/api/admin/machine/mode")
def set_machine_mode(req: MachineModeRequest, db: Session = Depends(get_db)):
    global HARDWARE_MODE
    settings = get_machine_settings(db)
    settings.hardware_mode = req.hardware_mode
    HARDWARE_MODE = req.hardware_mode
    db.commit()
    return {
        "hardware_mode": HARDWARE_MODE,
        "mode": "HARDWARE" if HARDWARE_MODE else "SIMULATION",
        "message": f"Switched to {'ESP32 Hardware' if HARDWARE_MODE else 'Software Simulation'} Mode."
    }

@app.post("/api/admin/machine/abort")
def abort_active_dispense():
    global hardware_active_job
    aborted = False
    if hardware_active_job and hardware_active_job.get("status") == "DISPENSING":
        hardware_active_job["status"] = "COMPLETED"
        aborted = True
    for jid, jdata in active_dispenses.items():
        if jdata.get("status") == "DISPENSING":
            jdata["status"] = "STOPPED"
            aborted = True
    return {"aborted": aborted, "message": "Emergency STOP sent to dispenser!" if aborted else "No active dispense running."}

# --- Cloud Storage Mode & Backup / Restore Endpoints ---

@app.get("/api/system/storage-status")
def get_storage_status(db: Session = Depends(get_db)):
    """Report whether data persists across cloud container restarts/redeploys."""
    if IS_POSTGRES:
        mode = "postgresql"
        persistent = True
        label = "PostgreSQL (Permanent Cloud Database)"
    elif DATA_DIR:
        mode = "persistent_disk"
        persistent = True
        label = f"Persistent Disk ({DATA_DIR})"
    else:
        mode = "ephemeral_sqlite"
        persistent = False
        label = "Temporary Local SQLite (Resets on Cloud Sleep/Redeploy)"

    return {
        "persistent": persistent,
        "mode": mode,
        "label": label,
        "beneficiaries_count": db.query(models.Beneficiary).count()
    }

@app.get("/api/admin/backup")
def export_admin_backup(db: Session = Depends(get_db)):
    """Export all beneficiaries, family members, embedded face photos, and transactions as JSON."""
    bens = db.query(models.Beneficiary).all()
    ben_list = []
    for b in bens:
        members = [{
            "name": m.name,
            "relation": m.relation,
            "age": m.age,
            "photo_url": m.photo_url,
            "photo_data": m.photo_data
        } for m in (b.members or [])]
        ben_list.append({
            "beneficiary_id": b.beneficiary_id,
            "name": b.name,
            "family_members": b.family_members,
            "monthly_entitlement": b.monthly_entitlement,
            "bonus_quantity": b.bonus_quantity,
            "bonus_reason": b.bonus_reason,
            "carryover_quantity": b.carryover_quantity,
            "collected_quantity": b.collected_quantity,
            "preferred_monthly_limit": b.preferred_monthly_limit,
            "current_month_label": b.current_month_label,
            "card_category": b.card_category,
            "phone_number": b.phone_number,
            "address": b.address,
            "status": b.status,
            "photo_url": b.photo_url,
            "photo_data": b.photo_data,
            "members": members
        })

    txns = [{
        "transaction_id": t.transaction_id,
        "beneficiary_id": t.beneficiary_id,
        "target_quantity": t.target_quantity,
        "actual_quantity": t.actual_quantity,
        "status": t.status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None
    } for t in db.query(models.Transaction).all()]

    return {
        "exported_at": datetime.utcnow().isoformat(),
        "version": 1,
        "beneficiaries": ben_list,
        "transactions": txns
    }

class BackupRestoreRequest(BaseModel):
    beneficiaries: List[dict]
    transactions: Optional[List[dict]] = []

@app.post("/api/admin/restore")
def restore_admin_backup(req: BackupRestoreRequest, db: Session = Depends(get_db)):
    """Upsert beneficiaries, face photos, members, and transactions from a JSON backup."""
    restored_bens = 0
    for item in (req.beneficiaries or []):
        bid = str(item.get("beneficiary_id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not bid or not name:
            continue

        b = db.query(models.Beneficiary).filter(models.Beneficiary.beneficiary_id == bid).first()
        if not b:
            b = models.Beneficiary(beneficiary_id=bid, name=name, family_members=1, monthly_entitlement=5.0)
            db.add(b)
            db.flush()

        b.name = name
        b.family_members = int(item.get("family_members") or 1)
        b.monthly_entitlement = float(item.get("monthly_entitlement") or 0.0)
        b.bonus_quantity = float(item.get("bonus_quantity") or 0.0)
        b.bonus_reason = item.get("bonus_reason")
        b.carryover_quantity = float(item.get("carryover_quantity") or 0.0)
        b.collected_quantity = float(item.get("collected_quantity") or 0.0)
        b.preferred_monthly_limit = item.get("preferred_monthly_limit")
        b.current_month_label = item.get("current_month_label") or datetime.now().strftime("%Y-%m")
        b.card_category = item.get("card_category") or "PHH"
        b.phone_number = item.get("phone_number")
        b.address = item.get("address")
        b.status = item.get("status") or "Active"
        b.photo_url = item.get("photo_url") or f"/uploads/faces/{bid}_registered.jpg"
        if item.get("photo_data"):
            b.photo_data = item["photo_data"]
            _restore_face_to_disk(b.photo_data, f"{bid}_registered.jpg")

        members_in = item.get("members")
        if isinstance(members_in, list):
            db.query(models.FamilyMember).filter(models.FamilyMember.beneficiary_id == bid).delete()
            for idx, m in enumerate(members_in):
                m_name = str(m.get("name") or "").strip()
                if not m_name:
                    continue
                m_fname = f"{bid}_member_{idx + 1}.jpg"
                m_url = m.get("photo_url")
                m_data = m.get("photo_data")
                if m_data:
                    _restore_face_to_disk(m_data, m_fname)
                    m_url = m_url or f"/uploads/faces/{m_fname}"
                db.add(models.FamilyMember(
                    beneficiary_id=bid,
                    name=m_name,
                    relation=m.get("relation") or "Member",
                    age=m.get("age"),
                    photo_url=m_url,
                    photo_data=m_data
                ))
        restored_bens += 1

    restored_txns = 0
    for tx in (req.transactions or []):
        tx_id = str(tx.get("transaction_id") or "").strip()
        if not tx_id:
            continue
        if db.query(models.Transaction).filter(models.Transaction.transaction_id == tx_id).first():
            continue
        created_at = datetime.utcnow()
        completed_at = datetime.utcnow()
        try:
            if tx.get("created_at"):
                created_at = datetime.fromisoformat(str(tx["created_at"]).replace("Z", ""))
            if tx.get("completed_at"):
                completed_at = datetime.fromisoformat(str(tx["completed_at"]).replace("Z", ""))
        except Exception:
            pass
        db.add(models.Transaction(
            transaction_id=tx_id,
            beneficiary_id=str(tx.get("beneficiary_id") or ""),
            target_quantity=float(tx.get("target_quantity") or 0.0),
            actual_quantity=float(tx.get("actual_quantity") or 0.0),
            status=tx.get("status") or "Completed",
            created_at=created_at,
            completed_at=completed_at
        ))
        restored_txns += 1

    db.commit()
    return {"message": f"Restored {restored_bens} beneficiaries and {restored_txns} transactions."}

# --- Citizen / Beneficiary Self-Service Portal Endpoints ---

@app.get("/api/portal/beneficiary/{beneficiary_id}")
def get_beneficiary_portal_overview(beneficiary_id: str, db: Session = Depends(get_db)):
    b = find_beneficiary_by_code(db, beneficiary_id)
    if not b:
        raise HTTPException(status_code=404, detail="Beneficiary ID not found. Please check your Ration Card / Beneficiary ID.")

    txns = db.query(models.Transaction).filter(
        models.Transaction.beneficiary_id == b.beneficiary_id
    ).order_by(models.Transaction.created_at.desc()).all()

    ledger = db.query(models.QuotaLedger).filter(
        models.QuotaLedger.beneficiary_id == b.beneficiary_id
    ).order_by(models.QuotaLedger.created_at.desc()).all()

    completed_txns = [t for t in txns if t.status == models.TransactionStatus.COMPLETED.value]
    last_taken_at = completed_txns[0].completed_at.isoformat() if completed_txns else None
    all_time_collected = round(sum(t.actual_quantity for t in completed_txns), 3)
    settings = get_machine_settings(db)

    cat = b.card_category or "PHH"
    announcements = db.query(models.GovtAnnouncement).filter(
        models.GovtAnnouncement.is_active == True
    ).order_by(models.GovtAnnouncement.created_at.desc()).all()
    matched_announcements = [{
        "id": a.id,
        "title": a.title,
        "message": a.message,
        "badge_type": a.badge_type,
        "target_category": a.target_category,
        "created_at": a.created_at.isoformat()
    } for a in announcements if a.target_category in ("ALL", cat)]

    if (b.collected_quantity or 0.0) <= 0:
        ration_status = "NOT_TAKEN"
    elif b.remaining_quantity > 0:
        ration_status = "PARTIALLY_TAKEN"
    else:
        ration_status = "FULLY_COLLECTED"

    data = serialize_beneficiary(b)
    data.update({
        "ration_status": ration_status,
        "has_taken_ration": (b.collected_quantity or 0.0) > 0,
        "last_taken_at": last_taken_at,
        "machine_locked": bool(settings.is_locked),
        "lock_reason": settings.lock_reason,
        "announcements": matched_announcements,
        "total_transactions_count": len(txns),
        "total_all_time_collected": max(all_time_collected, round(b.collected_quantity or 0.0, 3)),
        "transactions": [{
            "transaction_id": t.transaction_id,
            "target_quantity": round(t.target_quantity, 3),
            "actual_quantity": round(t.actual_quantity, 3),
            "status": t.status,
            "created_at": t.created_at.isoformat(),
            "completed_at": t.completed_at.isoformat()
        } for t in txns],
        "quota_history": [{
            "month_label": row.month_label,
            "base_entitlement": round(row.base_entitlement, 3),
            "carryover_in": round(row.carryover_in, 3),
            "collected": round(row.collected, 3),
            "carryover_out": round(row.carryover_out, 3),
            "notes": row.notes,
            "created_at": row.created_at.isoformat()
        } for row in ledger]
    })
    return data

class WithdrawalPreferenceRequest(BaseModel):
    preferred_monthly_limit: Optional[float] = None

@app.post("/api/portal/beneficiary/{beneficiary_id}/withdrawal-preference")
def update_withdrawal_preference(beneficiary_id: str, req: WithdrawalPreferenceRequest, db: Session = Depends(get_db)):
    b = find_beneficiary_by_code(db, beneficiary_id)
    if not b:
        raise HTTPException(status_code=404, detail="Beneficiary not found")

    if req.preferred_monthly_limit is None:
        b.preferred_monthly_limit = None
        db.commit()
        return {
            "message": "Monthly withdrawal preference reset to full available quota.",
            "beneficiary": serialize_beneficiary(b)
        }

    limit = round(float(req.preferred_monthly_limit), 3)
    already_collected = round(b.collected_quantity or 0.0, 3)

    if limit < 0:
        raise HTTPException(status_code=400, detail="Withdrawal amount cannot be negative.")
    if limit < already_collected - 1e-6:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot set limit below {already_collected:.2f} KG already collected this month."
        )
    if limit > b.total_quota + 1e-6:
        raise HTTPException(
            status_code=400,
            detail=f"Requested amount ({limit:.2f} KG) exceeds total available quota ({b.total_quota:.2f} KG)."
        )

    b.preferred_monthly_limit = min(limit, b.total_quota)
    db.commit()

    return {
        "message": f"Saved! You can withdraw up to {b.withdrawable_now:.2f} KG more this month. {b.reserved_for_next_month:.2f} KG will be credited to next month.",
        "beneficiary": serialize_beneficiary(b)
    }

def _next_month_str(month_label: str) -> str:
    try:
        year, month = map(int, month_label.split("-"))
        if month == 12:
            return f"{year + 1}-01"
        return f"{year}-{month + 1:02d}"
    except Exception:
        now = datetime.now()
        return f"{now.year + 1}-01" if now.month == 12 else f"{now.year}-{now.month + 1:02d}"

@app.post("/api/admin/rollover-month")
def rollover_month_quotas(db: Session = Depends(get_db)):
    """Close current billing cycle and credit unused quota of each beneficiary to next month."""
    beneficiaries = db.query(models.Beneficiary).all()
    if not beneficiaries:
        raise HTTPException(status_code=400, detail="No beneficiaries found")

    rolled_over_count = 0
    total_carryover_credited = 0.0
    prev_month = beneficiaries[0].current_month_label or datetime.now().strftime("%Y-%m")
    next_month = _next_month_str(prev_month)

    for b in beneficiaries:
        closing_month = b.current_month_label or prev_month
        unused = b.remaining_quantity
        carryover_in = round(b.carryover_quantity or 0.0, 3)
        collected = round(b.collected_quantity or 0.0, 3)

        ledger_entry = models.QuotaLedger(
            beneficiary_id=b.beneficiary_id,
            month_label=closing_month,
            base_entitlement=round((b.monthly_entitlement or 0.0) + (b.bonus_quantity or 0.0), 3),
            carryover_in=carryover_in,
            collected=collected,
            carryover_out=unused,
            notes=f"Credited {unused:.2f} KG unused balance to {next_month}"
        )
        db.add(ledger_entry)

        b.carryover_quantity = unused
        b.bonus_quantity = 0.0
        b.bonus_reason = None
        b.collected_quantity = 0.0
        b.preferred_monthly_limit = None
        b.current_month_label = next_month
        rolled_over_count += 1
        total_carryover_credited = round(total_carryover_credited + unused, 3)

    db.commit()
    return {
        "message": f"Closed cycle {prev_month} and opened {next_month}. Credited {total_carryover_credited:.2f} KG across {rolled_over_count} beneficiaries.",
        "previous_month": prev_month,
        "new_month": next_month,
        "rolled_over_count": rolled_over_count,
        "total_carryover_credited": total_carryover_credited
    }

@app.get("/api/transactions")
def get_transactions(db: Session = Depends(get_db)):
    transactions = db.query(models.Transaction).order_by(models.Transaction.created_at.desc()).all()
    return [{
        "transaction_id": t.transaction_id,
        "beneficiary_id": t.beneficiary_id,
        "target_quantity": t.target_quantity,
        "actual_quantity": t.actual_quantity,
        "status": t.status,
        "created_at": t.created_at.isoformat(),
        "completed_at": t.completed_at.isoformat()
    } for t in transactions]

@app.delete("/api/transactions")
def clear_transactions(db: Session = Depends(get_db)):
    settings = get_machine_settings(db)
    dispensed_reset = round(settings.total_dispensed_stock_kg or 0.0, 3)
    if dispensed_reset > 0:
        cap = round(settings.machine_capacity_kg or 50.0, 3)
        current_hopper = round(settings.hopper_stock_kg or 0.0, 3)
        new_hopper = min(cap, round(current_hopper + dispensed_reset, 3))
        overflow = round(max(0.0, (current_hopper + dispensed_reset) - cap), 3)
        settings.hopper_stock_kg = new_hopper
        if overflow > 0:
            dealer = _get_dealer_by_shop_or_default(db, None, settings)
            if dealer:
                dealer.filled_kg = round(max(0.0, (dealer.filled_kg or 0.0) - overflow), 3)
        settings.total_dispensed_stock_kg = 0.0
        _sync_settings_from_dealers(db, settings)
    db.query(models.Transaction).delete()
    db.query(models.Beneficiary).update({"collected_quantity": 0.0})
    db.commit()
    return {"message": "All transactions cleared and hopper stock restored cleanly"}

@app.get("/api/machine/status")
def get_machine_status(db: Session = Depends(get_db)):
    settings = get_machine_settings(db)
    base_payload = {
        "is_locked": bool(settings.is_locked),
        "lock_reason": settings.lock_reason or "",
        "hopper_stock_kg": round(settings.hopper_stock_kg or 0.0, 3),
        "is_low_stock": (settings.hopper_stock_kg or 0.0) <= (settings.low_stock_threshold_kg or 15.0),
        "active_job": hardware_active_job if HARDWARE_MODE else (list(active_dispenses.values())[0] if active_dispenses else None)
    }
    if HARDWARE_MODE:
        is_online = False
        if last_hardware_sync_time:
            delta = (datetime.now() - last_hardware_sync_time).total_seconds()
            if delta < 5.0:
                is_online = True
                
        if is_online:
            return {
                **base_payload,
                "status": "LOCKED" if settings.is_locked else "ONLINE",
                "mode": "HARDWARE",
                "components": {
                    "esp32": "Connected",
                    "arduino": "Connected",
                    "load_cell": "Active",
                    "servo": "Locked" if settings.is_locked else "Active",
                    "buzzer": "Active"
                }
            }
        else:
            return {
                **base_payload,
                "status": "LOCKED" if settings.is_locked else "OFFLINE",
                "mode": "HARDWARE",
                "components": {
                    "esp32": "Disconnected",
                    "arduino": "Disconnected",
                    "load_cell": "Offline",
                    "servo": "Offline",
                    "buzzer": "Offline"
                }
            }
    else:
        return {
            **base_payload,
            "status": "LOCKED" if settings.is_locked else "ONLINE",
            "mode": "SIMULATION",
            "components": {
                "esp32": "Simulation Ready",
                "arduino": "Simulation Ready",
                "load_cell": "Simulation Active",
                "servo": "Locked" if settings.is_locked else "Simulation Active",
                "buzzer": "Simulation Active"
            }
        }

@app.get("/api/hardware/diagnostics")
def get_hardware_diagnostics():
    if not HARDWARE_MODE:
        return {
            "load_cell": {"status": "OK", "value": "Simulation Active"},
            "servo": {"status": "OK", "value": "Simulation Active"},
            "led_red": {"status": "OK", "value": "OFF"},
            "led_yellow": {"status": "OK", "value": "ON"},
            "led_green": {"status": "OK", "value": "OFF"},
            "lcd": {"status": "OK", "value": "Simulation Ready"},
            "buzzer": {"status": "OK", "value": "Ready"}
        }
    return hardware_diagnostics

# Mount uploads for face snapshots (uses persistent DATA_DIR/uploads when configured)
os.makedirs(UPLOADS_DIR, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")

# Mount static files at the end
# Assuming frontend files are in ../frontend relative to backend
static_dir = os.path.join(os.path.dirname(__file__), "..", "frontend")
app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/admin/{path:path}")
@app.head("/admin/{path:path}")
def serve_admin_app(path: str):
    return FileResponse(os.path.join(static_dir, "admin.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

@app.get("/admin")
@app.head("/admin")
def serve_admin_base():
    return FileResponse(os.path.join(static_dir, "admin.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

@app.get("/portal/{path:path}")
@app.head("/portal/{path:path}")
def serve_portal_subpath(path: str):
    return FileResponse(os.path.join(static_dir, "portal.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

@app.get("/portal")
@app.head("/portal")
@app.get("/beneficiary")
@app.head("/beneficiary")
def serve_portal_base():
    return FileResponse(os.path.join(static_dir, "portal.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

@app.get("/dealer/{path:path}")
@app.head("/dealer/{path:path}")
def serve_dealer_subpath(path: str):
    return FileResponse(os.path.join(static_dir, "dealer.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

@app.get("/dealer")
@app.head("/dealer")
def serve_dealer_base():
    return FileResponse(os.path.join(static_dir, "dealer.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

@app.get("/user")
@app.head("/user")
def serve_user_app():
    return FileResponse(os.path.join(static_dir, "index.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

@app.get("/")
@app.head("/")
def serve_root():
    return FileResponse(os.path.join(static_dir, "index.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
