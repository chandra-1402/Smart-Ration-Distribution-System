from sqlalchemy import Column, Integer, String, Text, Float, DateTime, Boolean, Enum, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
import enum
from database import Base

class BeneficiaryStatus(enum.Enum):
    ACTIVE = "Active"
    INACTIVE = "Inactive"

class TransactionStatus(enum.Enum):
    COMPLETED = "Completed"
    FAILED = "Failed"
    PENDING = "Pending"

class DispenseJobStatus(enum.Enum):
    DISPENSING = "DISPENSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    IDLE = "IDLE"

class Beneficiary(Base):
    __tablename__ = "beneficiaries"

    id = Column(Integer, primary_key=True, index=True)
    beneficiary_id = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    family_members = Column(Integer, nullable=False)
    monthly_entitlement = Column(Float, nullable=False)
    bonus_quantity = Column(Float, default=0.0)
    bonus_reason = Column(String, nullable=True)
    carryover_quantity = Column(Float, default=0.0)
    collected_quantity = Column(Float, default=0.0)
    preferred_monthly_limit = Column(Float, nullable=True)
    current_month_label = Column(String, default=lambda: datetime.now().strftime("%Y-%m"))
    card_category = Column(String, default="PHH")
    phone_number = Column(String, nullable=True)
    address = Column(String, nullable=True)
    status = Column(String, default=BeneficiaryStatus.ACTIVE.value)
    photo_url = Column(String, nullable=True)
    photo_data = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    members = relationship("FamilyMember", back_populates="household", cascade="all, delete-orphan")

    @property
    def total_quota(self):
        return round(
            (self.monthly_entitlement or 0.0)
            + (self.carryover_quantity or 0.0)
            + (self.bonus_quantity or 0.0),
            3,
        )

    @property
    def remaining_quantity(self):
        return round(max(0.0, self.total_quota - (self.collected_quantity or 0.0)), 3)

    @property
    def withdrawable_now(self):
        rem = self.remaining_quantity
        if self.preferred_monthly_limit is not None:
            cap_left = max(0.0, self.preferred_monthly_limit - (self.collected_quantity or 0.0))
            return round(min(rem, cap_left), 3)
        return rem

    @property
    def reserved_for_next_month(self):
        return round(max(0.0, self.remaining_quantity - self.withdrawable_now), 3)

class QuotaLedger(Base):
    __tablename__ = "quota_ledger"

    id = Column(Integer, primary_key=True, index=True)
    beneficiary_id = Column(String, ForeignKey("beneficiaries.beneficiary_id"), nullable=False, index=True)
    month_label = Column(String, nullable=False)
    base_entitlement = Column(Float, nullable=False)
    carryover_in = Column(Float, default=0.0)
    collected = Column(Float, default=0.0)
    carryover_out = Column(Float, default=0.0)
    notes = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(String, unique=True, index=True, nullable=False)
    beneficiary_id = Column(String, ForeignKey("beneficiaries.beneficiary_id"), nullable=False)
    target_quantity = Column(Float, nullable=False)
    actual_quantity = Column(Float, nullable=False)
    status = Column(String, default=TransactionStatus.COMPLETED.value)
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, default=datetime.utcnow)

class Admin(Base):
    __tablename__ = "admins"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, default="admin")
    created_at = Column(DateTime, default=datetime.utcnow)

class FamilyMember(Base):
    __tablename__ = "family_members"

    id = Column(Integer, primary_key=True, index=True)
    beneficiary_id = Column(String, ForeignKey("beneficiaries.beneficiary_id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    relation = Column(String, default="Member")
    age = Column(Integer, nullable=True)
    photo_url = Column(String, nullable=True)
    photo_data = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    household = relationship("Beneficiary", back_populates="members")

class GovtAnnouncement(Base):
    __tablename__ = "govt_announcements"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    message = Column(String, nullable=False)
    badge_type = Column(String, default="BONUS")  # BONUS, ALERT, INFO
    target_category = Column(String, default="ALL")  # ALL, AAY, PHH, BPL, APL
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class MachineSettings(Base):
    __tablename__ = "machine_settings"

    id = Column(Integer, primary_key=True, index=True)
    machine_capacity_kg = Column(Float, default=50.0)
    hopper_stock_kg = Column(Float, default=50.0)
    dealer_reserve_kg = Column(Float, default=50.0)
    govt_issued_total_kg = Column(Float, default=100.0)
    total_dispensed_stock_kg = Column(Float, default=0.0)
    total_loaded_kg = Column(Float, default=50.0)
    low_stock_threshold_kg = Column(Float, default=10.0)
    dealer_name = Column(String, default="Vikram Singh")
    dealer_shop_id = Column(String, default="FPS-JH-01")
    is_locked = Column(Boolean, default=False)
    hopper_unlocked = Column(Boolean, default=False)
    lock_reason = Column(String, nullable=True)
    hardware_mode = Column(Boolean, default=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class Dealer(Base):
    __tablename__ = "dealers"

    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    address = Column(String, nullable=True)
    machine_id = Column(String, default="ESP32_01")
    supplied_kg = Column(Float, default=0.0)
    filled_kg = Column(Float, default=0.0)
    status = Column(String, default="Active")  # Active, Suspended
    created_at = Column(DateTime, default=datetime.utcnow)

    @property
    def reserve_kg(self):
        return round(max(0.0, (self.supplied_kg or 0.0) - (self.filled_kg or 0.0)), 3)

class GovtStockIssue(Base):
    __tablename__ = "govt_stock_issues"

    id = Column(Integer, primary_key=True, index=True)
    issued_kg = Column(Float, nullable=False)
    dealer_shop_id = Column(String, default="FPS-JH-01")
    dealer_name = Column(String, default="Vikram Singh")
    challan_no = Column(String, nullable=True)
    notes = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class StockRefillLog(Base):
    __tablename__ = "stock_refills"

    id = Column(Integer, primary_key=True, index=True)
    added_kg = Column(Float, nullable=False)
    previous_stock = Column(Float, nullable=False)
    new_stock = Column(Float, nullable=False)
    supplier_note = Column(String, nullable=True)
    dealer_name = Column(String, default="Vikram Singh")
    dealer_shop_id = Column(String, default="FPS-JH-01")
    verification_status = Column(String, default="PENDING")  # PENDING, VERIFIED, REJECTED
    admin_notes = Column(String, nullable=True)
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class DealerActionLog(Base):
    __tablename__ = "dealer_actions"

    id = Column(Integer, primary_key=True, index=True)
    dealer_shop_id = Column(String, default="FPS-JH-01")
    dealer_name = Column(String, default="Vikram Singh")
    action_type = Column(String, nullable=False)  # MAINTENANCE, TARE_CALIBRATION, CLEANING, ISSUE_REPORT
    description = Column(String, nullable=False)
    verification_status = Column(String, default="PENDING")  # PENDING, VERIFIED, FLAGGED
    admin_notes = Column(String, nullable=True)
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class DealerNotification(Base):
    __tablename__ = "dealer_notifications"

    id = Column(Integer, primary_key=True, index=True)
    dealer_shop_id = Column(String, default="FPS-JH-01")
    alert_type = Column(String, nullable=False)  # LOW_STOCK, OUT_OF_STOCK, GOVT_STOCK_ISSUED, ADMIN_VERIFICATION
    title = Column(String, nullable=False)
    message = Column(String, nullable=False)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class BiometricAuditLog(Base):
    __tablename__ = "biometric_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    beneficiary_id = Column(String, nullable=False, index=True)
    attempted_name = Column(String, nullable=True)
    matched = Column(Boolean, default=False)
    confidence = Column(Float, default=0.0)
    cos_sim = Column(Float, default=0.0)
    matched_member_name = Column(String, nullable=True)
    snapshot_url = Column(String, nullable=True)
    snapshot_data = Column(String, nullable=True)
    reason = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class DispenseJob(Base):
    __tablename__ = "dispense_jobs"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(String, unique=True, index=True, nullable=False)
    beneficiary_id = Column(String, ForeignKey("beneficiaries.beneficiary_id"), nullable=False)
    target_weight = Column(Float, nullable=False)
    current_weight = Column(Float, default=0.0)
    status = Column(String, default=DispenseJobStatus.IDLE.value)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
