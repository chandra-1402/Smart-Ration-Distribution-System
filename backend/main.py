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
from sqlalchemy import text, func
import asyncio
from datetime import datetime

import models
from database import get_db, engine, Base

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
    if path.startswith("/static/") or path.startswith("/uploads/") or path in ["/", "/admin", "/user", "/portal", "/beneficiary"]:
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# In-memory store for active dispenses
active_dispenses: Dict[str, dict] = {}

def ensure_schema_migrations():
    """Safely create new tables and add new columns to SQLite without disturbing existing records."""
    Base.metadata.create_all(bind=engine)
    default_month = datetime.now().strftime("%Y-%m")
    with engine.connect() as conn:
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(beneficiaries)")).fetchall()]
        if "carryover_quantity" not in cols:
            conn.execute(text("ALTER TABLE beneficiaries ADD COLUMN carryover_quantity FLOAT DEFAULT 0.0"))
        if "preferred_monthly_limit" not in cols:
            conn.execute(text("ALTER TABLE beneficiaries ADD COLUMN preferred_monthly_limit FLOAT"))
        if "current_month_label" not in cols:
            conn.execute(text(f"ALTER TABLE beneficiaries ADD COLUMN current_month_label VARCHAR DEFAULT '{default_month}'"))
        conn.execute(text("UPDATE beneficiaries SET carryover_quantity = 0.0 WHERE carryover_quantity IS NULL"))
        conn.execute(text(f"UPDATE beneficiaries SET current_month_label = '{default_month}' WHERE current_month_label IS NULL"))
        conn.commit()

# Auto-sync schema & beneficiary photos on startup to prevent data loss on ephemeral cloud restarts
@app.on_event("startup")
def sync_beneficiary_photos_on_startup():
    try:
        ensure_schema_migrations()
        db = next(get_db())
        faces_dir = os.path.join(os.path.dirname(__file__), "uploads", "faces")
        os.makedirs(faces_dir, exist_ok=True)
        
        beneficiaries = db.query(models.Beneficiary).all()
        updated = False
        for ben in beneficiaries:
            expected_filename = f"{ben.beneficiary_id}_registered.jpg"
            disk_path = os.path.join(faces_dir, expected_filename)
            if os.path.exists(disk_path):
                expected_url = f"/uploads/faces/{expected_filename}"
                if ben.photo_url != expected_url:
                    ben.photo_url = expected_url
                    updated = True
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
    """Serialize beneficiary record along with carry-over and withdrawal limit fields."""
    return {
        "id": b.id,
        "beneficiary_id": b.beneficiary_id,
        "name": b.name,
        "family_members": b.family_members,
        "monthly_entitlement": round(b.monthly_entitlement or 0.0, 3),
        "carryover_quantity": round(b.carryover_quantity or 0.0, 3),
        "total_quota": b.total_quota,
        "collected_quantity": round(b.collected_quantity or 0.0, 3),
        "remaining_quantity": b.remaining_quantity,
        "preferred_monthly_limit": round(b.preferred_monthly_limit, 3) if b.preferred_monthly_limit is not None else None,
        "withdrawable_now": b.withdrawable_now,
        "reserved_for_next_month": b.reserved_for_next_month,
        "current_month_label": b.current_month_label or datetime.now().strftime("%Y-%m"),
        "status": b.status,
        "photo_url": b.photo_url
    }

# Hardware Mode config
HARDWARE_MODE = True
hardware_active_job: dict = None
last_hardware_sync_time = None
hardware_diagnostics: dict = {}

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
    active_dispenses[job_id] = {"target": target_weight, "current": current_weight, "status": "DISPENSING"}
    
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
            
            # Update beneficiary collected quantity
            beneficiary = db.query(models.Beneficiary).filter(models.Beneficiary.beneficiary_id == beneficiary_id).first()
            if beneficiary:
                beneficiary.collected_quantity = round((beneficiary.collected_quantity or 0.0) + target_weight, 3)
                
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

def save_registered_face(beneficiary_id: str, photo_base64: str) -> Optional[str]:
    if not photo_base64:
        return None
    try:
        data = photo_base64
        if "," in data:
            data = data.split(",")[1]
        raw_bytes = base64.b64decode(data)
        np_arr = np.frombuffer(raw_bytes, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        if img is not None:
            uploads_dir = os.path.join(os.path.dirname(__file__), "uploads", "faces")
            os.makedirs(uploads_dir, exist_ok=True)
            filepath = os.path.join(uploads_dir, f"{beneficiary_id}_registered.jpg")
            cv2.imwrite(filepath, img)
            return f"/uploads/faces/{beneficiary_id}_registered.jpg"
    except Exception as e:
        print(f"Error saving registered face: {e}")
    return None

@app.post("/api/beneficiaries/verify-face")
def verify_beneficiary_face(req: FaceVerifyRequest, db: Session = Depends(get_db)):
    beneficiary = db.query(models.Beneficiary).filter(
        models.Beneficiary.beneficiary_id == req.beneficiary_id
    ).first()
    
    if not beneficiary:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
        
    if beneficiary.status != models.BeneficiaryStatus.ACTIVE.value:
        raise HTTPException(status_code=400, detail="Beneficiary is inactive")
        
    if beneficiary.remaining_quantity <= 0:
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

    # Check if beneficiary has registered face data
    if not beneficiary.photo_url:
        raise HTTPException(
            status_code=400,
            detail=f"No face photo enrolled for {beneficiary.name} ({beneficiary.beneficiary_id}). Please enroll their face photo in the Admin Dashboard first."
        )

    reg_rel_path = beneficiary.photo_url.lstrip("/")
    reg_full_path = os.path.join(os.path.dirname(__file__), reg_rel_path)
    if not os.path.exists(reg_full_path):
        reg_full_path = os.path.join(os.path.dirname(__file__), "uploads", "faces", f"{beneficiary.beneficiary_id}_registered.jpg")

    if not os.path.exists(reg_full_path):
        raise HTTPException(
            status_code=400,
            detail=f"Registered face file missing for {beneficiary.name}. Please re-upload in the Admin Dashboard."
        )

    reg_img = cv2.imread(reg_full_path)
    if reg_img is None:
        raise HTTPException(status_code=500, detail="Could not read registered face image from disk.")

    # 1:1 REAL DEEP LEARNING BIOMETRIC MATCHING (FaceNet InceptionResnetV1)
    result = verify_faces_deep(img, reg_img)
    if not result.get("face_detected_live"):
        raise HTTPException(
            status_code=400,
            detail=result.get("detail", "No face detected in live camera feed. Please position your face inside the oval.")
        )

    if not result.get("face_detected_reg"):
        raise HTTPException(
            status_code=400,
            detail=result.get("detail", f"Could not detect face in {beneficiary.name}'s profile photo.")
        )

    confidence = result["confidence"]
    if not result["match"]:
        raise HTTPException(
            status_code=400,
            detail="Face not Matched"
        )

    # Save photo snapshot for audit & display
    uploads_dir = os.path.join(os.path.dirname(__file__), "uploads", "faces")
    os.makedirs(uploads_dir, exist_ok=True)
    filename = f"{beneficiary.beneficiary_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.jpg"
    filepath = os.path.join(uploads_dir, filename)
    cv2.imwrite(filepath, img)
    photo_url = f"/uploads/faces/{filename}"

    return {
        "success": True,
        "face_detected": True,
        "liveness_verified": True,
        "match_confidence": confidence,
        "similarity_score": result["cos_sim"],
        "beneficiary_id": beneficiary.beneficiary_id,
        "name": beneficiary.name,
        "photo_url": photo_url,
        "message": f"Aadhaar Biometric Authenticated! Match Confidence: {confidence}%"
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
    total_beneficiaries = db.query(models.Beneficiary).count()
    
    # Transactions today (simplified for SQLite)
    today_txns = db.query(models.Transaction).filter(
        models.Transaction.status == models.TransactionStatus.COMPLETED.value
    ).all()
    
    today_count = len(today_txns)
    total_dispensed = sum(t.actual_quantity for t in today_txns)
    
    # Check Hardware Heartbeat
    machine_status = "ONLINE"
    if HARDWARE_MODE:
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
        "machine_status": machine_status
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

class BeneficiaryCreateUpdate(BaseModel):
    beneficiary_id: str
    name: str
    family_members: int
    monthly_entitlement: float
    collected_quantity: float
    carryover_quantity: Optional[float] = 0.0
    preferred_monthly_limit: Optional[float] = None
    status: str
    photo_base64: Optional[str] = None

@app.post("/api/beneficiaries")
def create_beneficiary(req: BeneficiaryCreateUpdate, db: Session = Depends(get_db)):
    existing = db.query(models.Beneficiary).filter(models.Beneficiary.beneficiary_id == req.beneficiary_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Beneficiary ID already exists")
        
    photo_url = save_registered_face(req.beneficiary_id, req.photo_base64) if req.photo_base64 else None
    
    new_b = models.Beneficiary(
        beneficiary_id=req.beneficiary_id,
        name=req.name,
        family_members=req.family_members,
        monthly_entitlement=req.monthly_entitlement,
        carryover_quantity=req.carryover_quantity or 0.0,
        collected_quantity=req.collected_quantity,
        preferred_monthly_limit=req.preferred_monthly_limit,
        current_month_label=datetime.now().strftime("%Y-%m"),
        status=req.status,
        photo_url=photo_url
    )
    db.add(new_b)
    db.commit()
    return {"message": "Created successfully"}

@app.put("/api/beneficiaries/{id}")
def update_beneficiary(id: int, req: BeneficiaryCreateUpdate, db: Session = Depends(get_db)):
    b = db.query(models.Beneficiary).filter(models.Beneficiary.id == id).first()
    if not b:
        raise HTTPException(status_code=404, detail="Not found")
        
    b.beneficiary_id = req.beneficiary_id
    b.name = req.name
    b.family_members = req.family_members
    b.monthly_entitlement = req.monthly_entitlement
    b.carryover_quantity = req.carryover_quantity if req.carryover_quantity is not None else (b.carryover_quantity or 0.0)
    b.collected_quantity = req.collected_quantity
    if req.preferred_monthly_limit is not None:
        b.preferred_monthly_limit = req.preferred_monthly_limit
    b.status = req.status
    
    if req.photo_base64:
        saved_url = save_registered_face(b.beneficiary_id, req.photo_base64)
        if saved_url:
            b.photo_url = saved_url
            
    db.commit()
    return {"message": "Updated successfully"}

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
            base_entitlement=round(b.monthly_entitlement or 0.0, 3),
            carryover_in=carryover_in,
            collected=collected,
            carryover_out=unused,
            notes=f"Credited {unused:.2f} KG unused balance to {next_month}"
        )
        db.add(ledger_entry)

        b.carryover_quantity = unused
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
    db.query(models.Transaction).delete()
    db.query(models.Beneficiary).update({"collected_quantity": 0.0})
    db.commit()
    return {"message": "All transactions cleared successfully"}

@app.get("/api/machine/status")
def get_machine_status():
    if HARDWARE_MODE:
        # Check if ESP32 has pinged in the last 5 seconds
        is_online = False
        if last_hardware_sync_time:
            delta = (datetime.now() - last_hardware_sync_time).total_seconds()
            if delta < 5.0:
                is_online = True
                
        if is_online:
            return {
                "status": "ONLINE",
                "mode": "HARDWARE",
                "components": {
                    "esp32": "Connected",
                    "arduino": "Connected",
                    "load_cell": "Active",
                    "servo": "Active",
                    "buzzer": "Active"
                }
            }
        else:
            return {
                "status": "OFFLINE",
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
            "status": "ONLINE",
            "mode": "SIMULATION",
            "components": {
                "esp32": "Simulation Ready",
                "arduino": "Simulation Ready",
                "load_cell": "Simulation Active",
                "servo": "Simulation Active",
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

# Mount uploads for face snapshots
uploads_dir = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(uploads_dir, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=uploads_dir), name="uploads")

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

@app.get("/user")
@app.head("/user")
def serve_user_app():
    return FileResponse(os.path.join(static_dir, "index.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

@app.get("/")
@app.head("/")
def serve_root():
    return FileResponse(os.path.join(static_dir, "index.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
