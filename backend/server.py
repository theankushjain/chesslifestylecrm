from dotenv import load_dotenv
from pathlib import Path

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

import os
import uuid
import bcrypt
import jwt
import logging
import asyncio
import base64
import urllib.parse
from datetime import datetime, timezone, timedelta, date
from typing import List, Optional, Dict, Any
from pywebpush import webpush, WebPushException

from fastapi import FastAPI, APIRouter, HTTPException, Request, Response, Depends, Body
from fastapi.middleware.gzip import GZipMiddleware
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, EmailStr

MONGO_URL = os.environ['MONGO_URL']
DB_NAME = os.environ['DB_NAME']
JWT_SECRET = os.environ['JWT_SECRET']
JWT_ALGO = "HS256"
VAPID_PRIVATE_KEY = os.environ.get('VAPID_PRIVATE_KEY', 'xJ0YpyDbP4lpkXtqdW4PZjbua6KSeuIH1Vv7t0yP23Q')
VAPID_PUBLIC_KEY = os.environ.get('VAPID_PUBLIC_KEY', 'BHlf7IzMwevNPIdQbesgcZNlcTjh5YN9n0ZjNAIidKHFYYePTa8mLzUAOpkontrOD3HqiKWxsKd9aygD8MaKXRU')
VAPID_CLAIMS = {"sub": "mailto:admin@thechesslifestyle.com"}
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@thechesslifestyle.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "At18zw9c18&")
FRONTEND_URL = os.environ.get('FRONTEND_URL', 'http://localhost:3000').rstrip('/')
EMERGENT_LLM_KEY = os.environ.get('EMERGENT_LLM_KEY', '')
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '')

client = AsyncIOMotorClient(MONGO_URL)
db = client[DB_NAME]

genai_client = None
if GEMINI_API_KEY:
    try:
        from google import genai
        genai_client = genai.Client(api_key=GEMINI_API_KEY)
    except ImportError:
        pass

app = FastAPI(title="The Chess Lifestyle CRM")
api = APIRouter(prefix="/api")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("chess-crm")


def now_utc():
    return datetime.now(timezone.utc)

def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()

def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()

def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except Exception:
        return False

def make_token(user_id: str, role: str, ttl_minutes: int = 52560000) -> str: # 100 years
    payload = {
        "sub": user_id,
        "role": role,
        "exp": now_utc() + timedelta(minutes=ttl_minutes),
        "iat": now_utc(),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)

def decode_token(token: str) -> dict:
    return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])

async def get_current_user(request: Request) -> dict:
    token = request.cookies.get("access_token")
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:]
    if not token:
        raise HTTPException(401, "Not authenticated")
    try:
        payload = decode_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")
    user = await db.users.find_one({"_id": payload["sub"]}, {"password_hash": 0})
    if not user:
        raise HTTPException(401, "User not found")
    return user

def require_roles(*roles):
    async def dep(user: dict = Depends(get_current_user)):
        if user["role"] not in roles:
            raise HTTPException(403, "Forbidden")
        return user
    return dep

def clean(doc: dict) -> dict:
    if not doc:
        return doc
    if "_id" in doc:
        doc["id"] = doc.pop("_id")
    doc.pop("password_hash", None)
    return doc


# Models
class LoginBody(BaseModel):
    email: EmailStr
    password: str

class StudentIn(BaseModel):
    name: str
    phone: str = ""
    email: str = ""
    parent_name: str = ""
    parent_phone: str = ""
    level: str = "Beginner"
    monthly_fee: float = 0
    fee_type: str = "monthly"
    fee_amount: float = 0
    notes: str = ""
    status: str = "active"
    dob: Optional[str] = None  # YYYY-MM-DD
    tags: list[str] = []
    grade: str = ""
    school: str = ""
    father_occupation: str = ""
    mother_occupation: str = ""
    hobby: str = ""
    lichess_username: str = ""
    chesscom_username: str = ""
    institute_id: Optional[str] = None
    institute_name: Optional[str] = None
    progress_updated_at: Optional[str] = None

class AccountCreate(BaseModel):
    email: str
    password: str

class StudentUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    parent_name: Optional[str] = None
    parent_phone: Optional[str] = None
    level: Optional[str] = None
    monthly_fee: Optional[float] = None
    fee_type: Optional[str] = None
    fee_amount: Optional[float] = None
    notes: Optional[str] = None
    status: Optional[str] = None
    dob: Optional[str] = None
    tags: Optional[list[str]] = None
    grade: Optional[str] = None
    school: Optional[str] = None
    father_occupation: Optional[str] = None
    mother_occupation: Optional[str] = None
    hobby: Optional[str] = None
    lichess_username: Optional[str] = None
    chesscom_username: Optional[str] = None
    institute_id: Optional[str] = None
    institute_name: Optional[str] = None
    progress_updated_at: Optional[str] = None

class PaymentDetailsIn(BaseModel):
    account_name: Optional[str] = "The Chess Lifestyle"
    upi_id: Optional[str] = "ankushjainr2@ybl"
    bank_name: Optional[str] = ""
    account_number: Optional[str] = ""
    ifsc_code: Optional[str] = ""
    qr_code_url: Optional[str] = None
    notes: Optional[str] = "Please scan the QR code to complete your payment instantly."

class PaymentDetailsUpdate(BaseModel):
    account_name: Optional[str] = None
    upi_id: Optional[str] = None
    bank_name: Optional[str] = None
    account_number: Optional[str] = None
    ifsc_code: Optional[str] = None
    qr_code_url: Optional[str] = None
    notes: Optional[str] = None

class InstituteIn(BaseModel):
    name: str
    type: str = "School"  # School, Society, Academy, Club, Other
    contact_person: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    notes: str = ""
    status: str = "active"
    logo_url: Optional[str] = None
    has_custom_payment_details: bool = False
    payment_details: Optional[dict] = None

class InstituteUpdate(BaseModel):
    name: Optional[str] = None
    type: Optional[str] = None
    contact_person: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None
    logo_url: Optional[str] = None
    has_custom_payment_details: Optional[bool] = None
    payment_details: Optional[dict] = None

class AssignStudentsIn(BaseModel):
    student_ids: list[str]

class StudentFormUpdate(BaseModel):
    name: Optional[str] = None
    dob: Optional[str] = None
    phone: Optional[str] = None
    grade: Optional[str] = None
    school: Optional[str] = None
    father_occupation: Optional[str] = None
    mother_occupation: Optional[str] = None
    hobby: Optional[str] = None
    lichess_username: Optional[str] = None
    chesscom_username: Optional[str] = None

class LeadIn(BaseModel):
    name: str
    phone: str = ""
    email: str = ""
    source: str = "Website"
    stage: str = "new"
    notes: str = ""
    next_follow_up: Optional[str] = None
    tags: list[str] = []

class LeadUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    source: Optional[str] = None
    stage: Optional[str] = None
    notes: Optional[str] = None
    next_follow_up: Optional[str] = None
    tags: Optional[list[str]] = None

class CallLogIn(BaseModel):
    outcome: str
    remarks: str = ""
    next_follow_up: Optional[str] = None

class AttendanceIn(BaseModel):
    student_id: str
    date: str
    status: str
    topic: str = ""
    topics: list[str] = []

class PaymentIn(BaseModel):
    student_id: str
    month: int
    year: int
    amount: float
    status: str = "unpaid"
    method: str = ""
    paid_date: Optional[str] = None
    notes: Optional[str] = ""

class PaymentUpdate(BaseModel):
    status: Optional[str] = None
    method: Optional[str] = None
    paid_date: Optional[str] = None
    amount: Optional[float] = None
    notes: Optional[str] = None

class GeneratePaymentsIn(BaseModel):
    institute_id: Optional[str] = None
    month: Optional[int] = None
    year: Optional[int] = None

class ChatIn(BaseModel):
    message: str
    session_id: Optional[str] = None

class ScheduleSlot(BaseModel):
    day: str  # mon,tue,wed,thu,fri,sat,sun
    time: str  # "HH:MM"
    duration_min: int = 60

class BatchIn(BaseModel):
    name: str
    level: str = "Beginner"
    coach: str = ""
    notes: str = ""
    institute_id: Optional[str] = None
    institute_name: Optional[str] = None
    student_ids: List[str] = []
    schedule: List[ScheduleSlot] = []

class BatchUpdate(BaseModel):
    name: Optional[str] = None
    level: Optional[str] = None
    coach: Optional[str] = None
    notes: Optional[str] = None
    institute_id: Optional[str] = None
    institute_name: Optional[str] = None
    student_ids: Optional[List[str]] = None
    schedule: Optional[List[ScheduleSlot]] = None

class TakeAttendanceIn(BaseModel):
    date: str
    topic: str = ""
    absent_ids: List[str] = []
    late_ids: List[str] = []
    selected_outcome_texts: Optional[List[str]] = []
    custom_topics: Optional[List[str]] = []

class TransactionIn(BaseModel):
    type: str
    category: str
    amount: float
    description: str = ""
    date: str
    investor: Optional[str] = None

class UserIn(BaseModel):
    name: str
    email: EmailStr
    password: str
    role: str
    linked_student_id: Optional[str] = None
    linked_institute_id: Optional[str] = None

class UserUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    linked_student_id: Optional[str] = None
    linked_institute_id: Optional[str] = None
    password: Optional[str] = None

class ProfileUpdate(BaseModel):
    name: Optional[str] = None
    password: Optional[str] = None

class TaskIn(BaseModel):
    title: str
    description: str = ""
    assignee: str
    due_date: Optional[str] = None
    pdf_url: Optional[str] = None
    pdf_name: Optional[str] = None
    pdf_file_id: Optional[str] = None
    pdf_type: Optional[str] = None  # 'upload' or 'link'
    pdf_size: Optional[int] = None

class TaskPdfUploadIn(BaseModel):
    filename: str
    data: str  # base64 string or data url
    size: Optional[int] = None

class TaskSolutionIn(BaseModel):
    solution_text: Optional[str] = ""
    solution_url: Optional[str] = None
    solution_name: Optional[str] = None
    solution_file_id: Optional[str] = None

class TaskUpdate(BaseModel):
    status: str

class FeedbackIn(BaseModel):
    satisfaction: int
    pacing: str
    suggestions: str

class RegistrationIn(BaseModel):
    parent_name: str
    contact_number: str
    child_name: str
    child_dob: str
    child_class: str
    child_experience: str

class ProgressOutcome(BaseModel):
    id: str
    level: str
    module: str
    text: str
    completed: bool
    completed_date: Optional[str] = None

class ProgressOutcomesIn(BaseModel):
    outcomes: List[ProgressOutcome]

class PushSubscriptionIn(BaseModel):
    subscription: Dict[str, Any]

class CustomPushIn(BaseModel):
    target: str
    message: str

async def notify_pending_tasks():
    try:
        pending = await db.tasks.find({"status": "pending"}).to_list(None)
        if pending:
            tasks_by_user = {}
            for t in pending:
                assignee = t.get("assignee")
                if assignee and assignee != "all_students":
                    tasks_by_user[assignee] = tasks_by_user.get(assignee, 0) + 1
            
            for uid, count in tasks_by_user.items():
                subs = await db.push_subscriptions.find({"user_id": uid}).to_list(None)
                for sub in subs:
                    try:
                        webpush(
                            subscription_info=sub["subscription"],
                            data=f"You have {count} pending task{'s' if count > 1 else ''}!",
                            vapid_private_key=VAPID_PRIVATE_KEY,
                            vapid_claims=VAPID_CLAIMS
                        )
                    except WebPushException as e:
                        if e.response and e.response.status_code in [404, 410]:
                            await db.push_subscriptions.delete_one({"_id": sub["_id"]})
    except Exception as e:
        logger.error(f"Push notification error: {e}")

async def check_pending_tasks_and_notify():
    while True:
        await notify_pending_tasks()
        await notify_unpaid_fees()
        await notify_daily_classes()
        await notify_lead_followups()
        await asyncio.sleep(28800) # Every 8 hours

async def notify_lead_followups():
    try:
        today = date.today()
        leads = await db.leads.find({"next_follow_up": {"$ne": None}}).to_list(None)
        
        due_count = 0
        for l in leads:
            if l.get("stage") in ("enrolled", "not_interested"):
                continue
            try:
                fu = date.fromisoformat(l["next_follow_up"])
            except Exception:
                continue
            if fu <= today:
                due_count += 1
                
        if due_count > 0:
            msg = f"Lead Follow-ups: You have {due_count} lead(s) to call today."
            
            users = await db.users.find({"role": "admin"}).to_list(None)
            user_ids = [u["_id"] for u in users]
            
            subs = await db.push_subscriptions.find({"user_id": {"$in": user_ids}}).to_list(None)
            for sub in subs:
                try:
                    webpush(
                        subscription_info=sub["subscription"],
                        data=msg,
                        vapid_private_key=VAPID_PRIVATE_KEY,
                        vapid_claims=VAPID_CLAIMS
                    )
                except WebPushException as e:
                    if e.response and e.response.status_code in [404, 410]:
                        await db.push_subscriptions.delete_one({"_id": sub["_id"]})
    except Exception as e:
        logger.error(f"Push notification error (lead follow-ups): {e}")

async def notify_unpaid_fees():
    try:
        today = date.today()
        cur_year, cur_month = today.year, today.month
        unpaid = await db.payments.find({
            "year": cur_year, "month": cur_month,
            "status": {"$in": ["unpaid", "overdue"]}
        }).to_list(None)
        
        if not unpaid:
            return
            
        count = len(unpaid)
        total_amount = sum(p.get("amount", 0) for p in unpaid)
        
        # Only mark student inactive when fees for current month is not paid AND has not been marked present for last 7 days
        unpaid_student_ids = list(set([p["student_id"] for p in unpaid]))
        if unpaid_student_ids:
            seven_days_ago = (today - timedelta(days=7)).isoformat()
            recent_attendances = await db.attendance.find({
                "student_id": {"$in": unpaid_student_ids},
                "date": {"$gte": seven_days_ago},
                "status": {"$in": ["present", "late"]}
            }).to_list(None)
            recently_present_sids = set(a["student_id"] for a in recent_attendances)

            # Inactivate only unpaid students who were NOT marked present in the last 7 days
            to_inactivate = [sid for sid in unpaid_student_ids if sid not in recently_present_sids]
            if to_inactivate:
                await db.students.update_many(
                    {"_id": {"$in": to_inactivate}, "status": "active"},
                    {"$set": {"status": "inactive", "updated_at": iso(now_utc())}}
                )

            # If a student was previously inactive or on hold but has attended in the last 7 days, restore them to active
            to_restore = [sid for sid in unpaid_student_ids if sid in recently_present_sids]
            if to_restore:
                await db.students.update_many(
                    {"_id": {"$in": to_restore}, "status": {"$in": ["on hold", "inactive"]}},
                    {"$set": {"status": "active", "updated_at": iso(now_utc())}}
                )
        
        admins = await db.users.find({"role": "admin"}).to_list(None)
        admin_ids = [a["_id"] for a in admins]
        
        subs = await db.push_subscriptions.find({"user_id": {"$in": admin_ids}}).to_list(None)
        for sub in subs:
            try:
                webpush(
                    subscription_info=sub["subscription"],
                    data=f"Unpaid Fees Reminder: {count} student(s) have unpaid fees this month, totaling Rs.{total_amount}.",
                    vapid_private_key=VAPID_PRIVATE_KEY,
                    vapid_claims=VAPID_CLAIMS
                )
            except WebPushException as e:
                if e.response and e.response.status_code in [404, 410]:
                    await db.push_subscriptions.delete_one({"_id": sub["_id"]})
    except Exception as e:
        logger.error(f"Push notification error (unpaid fees): {e}")

async def notify_daily_classes():
    try:
        today = date.today()
        days_map = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
        current_day = days_map[today.weekday()]
        
        batches = await db.batches.find().to_list(None)
        classes_today = 0
        for b in batches:
            for s in b.get("schedule", []):
                if s.get("day") == current_day:
                    classes_today += 1
        
        if classes_today > 0:
            msg = f"Schedule: You have {classes_today} class{'es' if classes_today > 1 else ''} to take today."
        else:
            msg = "Schedule: There are no classes scheduled for today."
            
        users = await db.users.find({"role": {"$in": ["admin", "staff"]}}).to_list(None)
        user_ids = [u["_id"] for u in users]
        
        subs = await db.push_subscriptions.find({"user_id": {"$in": user_ids}}).to_list(None)
        for sub in subs:
            try:
                webpush(
                    subscription_info=sub["subscription"],
                    data=msg,
                    vapid_private_key=VAPID_PRIVATE_KEY,
                    vapid_claims=VAPID_CLAIMS
                )
            except WebPushException as e:
                if e.response and e.response.status_code in [404, 410]:
                    await db.push_subscriptions.delete_one({"_id": sub["_id"]})
    except Exception as e:
        logger.error(f"Push notification error (daily classes): {e}")


async def check_completed_classes_and_notify():
    while True:
        try:
            now = datetime.now()
            days_map = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
            current_day = days_map[now.weekday()]
            
            batches = await db.batches.find().to_list(None)
            users = None
            
            for b in batches:
                for s in b.get("schedule", []):
                    if s.get("day") == current_day:
                        time_str = s.get("time") # "HH:MM"
                        duration = s.get("duration_min", 60)
                        if time_str:
                            try:
                                h, m = map(int, time_str.split(":"))
                                total_mins = h * 60 + m + duration
                                end_h = (total_mins // 60) % 24
                                end_m = total_mins % 60
                                
                                # Compare end time with current time
                                if end_h == now.hour and end_m == now.minute:
                                    if users is None:
                                        users = await db.users.find({"role": {"$in": ["admin", "staff"]}}).to_list(None)
                                    
                                    user_ids = [u["_id"] for u in users]
                                    subs = await db.push_subscriptions.find({"user_id": {"$in": user_ids}}).to_list(None)
                                    
                                    msg = f"Class Ended: {b.get('name', 'A class')} just finished! Please remember to mark attendance and update the students' progress reports."
                                    
                                    for sub in subs:
                                        try:
                                            webpush(
                                                subscription_info=sub["subscription"],
                                                data=msg,
                                                vapid_private_key=VAPID_PRIVATE_KEY,
                                                vapid_claims=VAPID_CLAIMS
                                            )
                                        except WebPushException as e:
                                            if e.response and e.response.status_code in [404, 410]:
                                                await db.push_subscriptions.delete_one({"_id": sub["_id"]})
                            except Exception:
                                pass
        except Exception as e:
            logger.error(f"Push notification error (completed classes): {e}")
            
        # Sleep until the start of the next minute
        now = datetime.now()
        sleep_time = 60 - now.second
        await asyncio.sleep(sleep_time)

async def notify_student_attendance_marked(student_id: str, attendance_date: str, status: str = "present", topic: Optional[str] = None):
    """Sends in-app and web push notification to student account(s) when attendance is marked present/late."""
    try:
        student = await db.students.find_one({"_id": student_id})
        student_name = student.get("name", "Student") if student else "Student"

        today_iso = date.today().isoformat()
        is_today = (attendance_date == today_iso)
        date_label = "today" if is_today else f"for {attendance_date}"

        status_label = "present" if status == "present" else "late (present)"
        topic_suffix = f" (Topic: {topic})" if topic else ""
        title = "Attendance Marked"
        message = f"You have been marked {status_label} {date_label}{topic_suffix}."

        # Find user accounts associated with this student
        student_users = await db.users.find({
            "role": "student",
            "linked_student_id": student_id
        }).to_list(None)

        if not student_users and student and student.get("email"):
            u = await db.users.find_one({"email": student["email"]})
            if u:
                student_users = [u]

        for u in student_users:
            uid = u["_id"]
            # 1. Store in db.notifications collection for persistent in-app notifications
            await db.notifications.delete_many({
                "user_id": uid,
                "student_id": student_id,
                "type": "attendance",
                "date": attendance_date
            })
            notif_doc = {
                "_id": str(uuid.uuid4()),
                "user_id": uid,
                "student_id": student_id,
                "type": "attendance",
                "title": title,
                "message": message,
                "date": attendance_date,
                "status": status,
                "read": False,
                "created_at": iso(now_utc())
            }
            await db.notifications.insert_one(notif_doc)

            # 2. Send Web Push Notification if user has web push subscriptions
            subs = await db.push_subscriptions.find({"user_id": uid}).to_list(None)
            for sub in subs:
                try:
                    payload = json.dumps({
                        "title": title,
                        "body": message,
                        "url": "/portal?tab=attendance"
                    })
                    webpush(
                        subscription_info=sub["subscription"],
                        data=payload,
                        vapid_private_key=VAPID_PRIVATE_KEY,
                        vapid_claims=VAPID_CLAIMS
                    )
                except WebPushException as e:
                    if e.response and e.response.status_code in [404, 410]:
                        await db.push_subscriptions.delete_one({"_id": sub["_id"]})
                except Exception as ex:
                    logger.warning(f"Could not deliver webpush to student {uid}: {ex}")
    except Exception as e:
        logger.error(f"Error in notify_student_attendance_marked: {e}")

@app.on_event("startup")
async def on_startup():
    async def _init_indexes_and_seeds():
        try:
            await asyncio.gather(
                db.users.create_index("email", unique=True),
                db.students.create_index("name"),
                db.leads.create_index("stage"),
                db.payments.create_index([("student_id", 1), ("year", 1), ("month", 1)], unique=True),
                db.payments.create_index([("year", 1), ("month", 1)]),
                db.payments.create_index("status"),
                db.transactions.create_index("date"),
                db.transactions.create_index("type"),
                db.tasks.create_index("assignee"),
                db.tasks.create_index("status"),
                db.task_files.create_index("created_at"),
                db.tasks.create_index([("created_at", -1)]),
                db.attendance.create_index([("student_id", 1), ("date", 1)]),
                db.attendance.create_index([("date", -1)]),
                db.batches.create_index("name"),
                db.institutes.create_index("name"),
                db.students.create_index("institute_id"),
                db.students.create_index("progress_updated_at"),
                db.students.create_index("status"),
                db.student_progress.create_index("student_id", unique=True),
                db.push_subscriptions.create_index("user_id"),
                db.notifications.create_index([("user_id", 1), ("read", 1)]),
                db.notifications.create_index([("user_id", 1), ("date", -1)]),
            )
            await seed_admin()
            await seed_demo_data()
            await backfill_dobs()
            await seed_batches()
            await seed_institutes()
            await backfill_student_progress_timestamps()
        except Exception as e:
            logger.error(f"Startup init error: {e}")

    asyncio.create_task(_init_indexes_and_seeds())
    asyncio.create_task(check_pending_tasks_and_notify())
    asyncio.create_task(check_completed_classes_and_notify())

async def backfill_student_progress_timestamps():
    """Ensure all students have progress_updated_at synced from existing student_progress records."""
    try:
        async for p in db.student_progress.find({}):
            sid = p.get("student_id")
            if not sid:
                continue
            ts = p.get("updated_at")
            outcomes = p.get("outcomes", [])
            completed_dates = [o.get("completed_date") for o in outcomes if o.get("completed") and o.get("completed_date")]
            latest_cdate = max(completed_dates) if completed_dates else None
            candidates = [cand for cand in [ts, latest_cdate] if cand]
            if candidates:
                best_ts = max(candidates)
                await db.students.update_one(
                    {"_id": sid},
                    {"$set": {"progress_updated_at": best_ts}}
                )
    except Exception as e:
        logger.error(f"Error backfilling progress timestamps: {e}")

async def backfill_dobs():
    """Backfill DOB for seeded students that were created before the DOB field existed."""
    today = date.today()
    presets = {
        "Aarav Mehta": (3, 12),
        "Diya Kapoor": (0, 14),
        "Kabir Reddy": (5, 9),
        "Ishaan Verma": (45, 11),
        "Aanya Iyer": (120, 13),
        "Vihaan Singh": (200, 10),
    }
    for name, (offset_days, age) in presets.items():
        s = await db.students.find_one({"name": name, "dob": {"$in": [None, ""]}})
        if not s:
            # also match students that are missing the field entirely
            s = await db.students.find_one({"name": name, "dob": {"$exists": False}})
        if s:
            bday = today + timedelta(days=offset_days)
            try:
                dob = date(bday.year - age, bday.month, bday.day)
            except ValueError:
                dob = date(bday.year - age, bday.month, 28)
            await db.students.update_one({"_id": s["_id"]}, {"$set": {"dob": dob.isoformat()}})

async def seed_admin():
    existing = await db.users.find_one({"email": ADMIN_EMAIL})
    if not existing:
        await db.users.insert_one({
            "_id": str(uuid.uuid4()),
            "email": ADMIN_EMAIL,
            "password_hash": hash_password(ADMIN_PASSWORD),
            "name": "Academy Admin",
            "role": "admin",
            "created_at": iso(now_utc()),
        })
        logger.info(f"Seeded admin: {ADMIN_EMAIL}")
    else:
        await db.users.update_one({"email": ADMIN_EMAIL}, {"$set": {"password_hash": hash_password(ADMIN_PASSWORD)}})

async def seed_demo_data():
    if await db.students.count_documents({}) > 0:
        return
    if not await db.users.find_one({"email": "staff@thechesslifestyle.com"}):
        await db.users.insert_one({
            "_id": str(uuid.uuid4()), "email": "staff@thechesslifestyle.com",
            "password_hash": hash_password("staff123"), "name": "Priya Sharma",
            "role": "staff", "created_at": iso(now_utc()),
        })

    students_data = [
        {"name": "Aarav Mehta", "phone": "+91-98765-11111", "parent_name": "Rohit Mehta", "parent_phone": "+91-98765-22222", "level": "Intermediate", "monthly_fee": 3000, "dob_offset_days": 3, "age": 12},
        {"name": "Diya Kapoor", "phone": "+91-98765-11112", "parent_name": "Sneha Kapoor", "parent_phone": "+91-98765-22223", "level": "Advanced", "monthly_fee": 4500, "dob_offset_days": 0, "age": 14},
        {"name": "Kabir Reddy", "phone": "+91-98765-11113", "parent_name": "Anil Reddy", "parent_phone": "+91-98765-22224", "level": "Beginner", "monthly_fee": 2500, "dob_offset_days": 5, "age": 9},
        {"name": "Ishaan Verma", "phone": "+91-98765-11114", "parent_name": "Vikas Verma", "parent_phone": "+91-98765-22225", "level": "Intermediate", "monthly_fee": 3000, "dob_offset_days": 45, "age": 11},
        {"name": "Aanya Iyer", "phone": "+91-98765-11115", "parent_name": "Meera Iyer", "parent_phone": "+91-98765-22226", "level": "Advanced", "monthly_fee": 4500, "dob_offset_days": 120, "age": 13},
        {"name": "Vihaan Singh", "phone": "+91-98765-11116", "parent_name": "Karan Singh", "parent_phone": "+91-98765-22227", "level": "Beginner", "monthly_fee": 2500, "dob_offset_days": 200, "age": 10},
    ]
    today = date.today()
    student_ids = []
    for s in students_data:
        sid = str(uuid.uuid4())
        student_ids.append(sid)
        # Build a DOB: (today + offset_days) minus `age` years => birthday is `offset_days` from today
        birthday_this_year = today + timedelta(days=s["dob_offset_days"])
        birth_year = birthday_this_year.year - s["age"]
        try:
            dob = date(birth_year, birthday_this_year.month, birthday_this_year.day)
        except ValueError:
            dob = date(birth_year, birthday_this_year.month, 28)
        payload = {k: v for k, v in s.items() if k not in ("dob_offset_days", "age")}
        await db.students.insert_one({
            "_id": sid, **payload, "email": "", "notes": "", "status": "active",
            "dob": dob.isoformat(),
            "joined_date": iso(now_utc() - timedelta(days=60)),
            "created_at": iso(now_utc()),
        })

    if not await db.users.find_one({"email": "aarav@student.com"}):
        await db.users.insert_one({
            "_id": str(uuid.uuid4()), "email": "aarav@student.com",
            "password_hash": hash_password("student123"), "name": "Aarav Mehta",
            "role": "student", "linked_student_id": student_ids[0],
            "created_at": iso(now_utc()),
        })

    today = date.today()
    for sid in student_ids:
        for d in range(0, 14, 2):
            day = today - timedelta(days=d)
            status_choice = "present" if (d + hash(sid)) % 4 != 0 else "absent"
            await db.attendance.insert_one({
                "_id": str(uuid.uuid4()), "student_id": sid,
                "date": day.isoformat(), "status": status_choice,
                "topic": ["Openings", "Endgames", "Tactics", "Middlegame"][d % 4],
                "created_at": iso(now_utc()),
            })

    cur = today
    prev_month = (cur.replace(day=1) - timedelta(days=1))
    for i, sid in enumerate(student_ids):
        await db.payments.insert_one({
            "_id": str(uuid.uuid4()), "student_id": sid,
            "month": prev_month.month, "year": prev_month.year,
            "amount": students_data[i]["monthly_fee"],
            "status": "paid" if i != 2 else "overdue",
            "method": "UPI" if i != 2 else "",
            "paid_date": iso(now_utc() - timedelta(days=20)) if i != 2 else None,
            "created_at": iso(now_utc()),
        })
        await db.payments.insert_one({
            "_id": str(uuid.uuid4()), "student_id": sid,
            "month": cur.month, "year": cur.year,
            "amount": students_data[i]["monthly_fee"],
            "status": "paid" if i % 3 == 0 else "unpaid",
            "method": "UPI" if i % 3 == 0 else "",
            "paid_date": iso(now_utc() - timedelta(days=2)) if i % 3 == 0 else None,
            "created_at": iso(now_utc()),
        })

    leads_data = [
        {"name": "Rahul Bansal", "phone": "+91-99887-10001", "source": "Instagram", "stage": "new", "notes": "Enquired about weekend classes"},
        {"name": "Sneha Nair", "phone": "+91-99887-10002", "source": "Website", "stage": "contacted", "notes": "Interested, wants trial next week"},
        {"name": "Mihir Joshi", "phone": "+91-99887-10003", "source": "Referral", "stage": "trial_scheduled", "notes": "Trial on Saturday 10 AM"},
        {"name": "Riya Deshmukh", "phone": "+91-99887-10004", "source": "Google Ads", "stage": "trial_done", "notes": "Trial done, considering options"},
        {"name": "Arjun Malhotra", "phone": "+91-99887-10005", "source": "Website", "stage": "enrolled", "notes": "Joined intermediate batch"},
        {"name": "Kavya Rao", "phone": "+91-99887-10006", "source": "Instagram", "stage": "not_interested", "notes": "Budget mismatch"},
        {"name": "Neel Gupta", "phone": "+91-99887-10007", "source": "Referral", "stage": "contacted", "notes": "Follow-up needed"},
    ]
    for i, l in enumerate(leads_data):
        lid = str(uuid.uuid4())
        follow_up = None
        if l["stage"] not in ("enrolled", "not_interested"):
            follow_up = (today + timedelta(days=(i % 3) - 1)).isoformat()
        await db.leads.insert_one({
            "_id": lid, **l, "email": "",
            "next_follow_up": follow_up,
            "call_logs": [
                {"id": str(uuid.uuid4()), "outcome": "answered" if i % 2 == 0 else "no_answer",
                 "remarks": l["notes"], "date": iso(now_utc() - timedelta(days=i+1))}
            ] if l["stage"] != "new" else [],
            "created_at": iso(now_utc() - timedelta(days=i*2)),
        })
    logger.info("Demo data seeded")


def get_progress_template():
    template = []
    current_level = ""
    current_module = ""
    filepath = ROOT_DIR.parent / "progress_report" / "progress_report.txt"
    if not filepath.exists():
        return template
    
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith("Level "):
                current_level = line
            elif line.startswith("Module "):
                current_module = line
            else:
                template.append({
                    "id": str(uuid.uuid4()),
                    "level": current_level,
                    "module": current_module,
                    "text": line,
                    "completed": False,
                    "completed_date": None
                })
    return template

async def sync_student_progress(sid: str):
    template = get_progress_template()
    doc = await db.student_progress.find_one({"student_id": sid})
    
    if not doc:
        outcomes = []
        for t in template:
            outcomes.append({**t, "id": str(uuid.uuid4())})
        doc = {
            "_id": str(uuid.uuid4()),
            "student_id": sid,
            "outcomes": outcomes,
            "created_at": iso(now_utc())
        }
        await db.student_progress.insert_one(doc)
    else:
        existing_map = {o["text"]: o for o in doc.get("outcomes", [])}
        new_outcomes = []
        added = False
        
        for t in template:
            if t["text"] in existing_map:
                new_outcomes.append(existing_map[t["text"]])
            else:
                new_outcomes.append({**t, "id": str(uuid.uuid4())})
                added = True
                
        if added:
            doc["outcomes"] = new_outcomes
            await db.student_progress.update_one(
                {"_id": doc["_id"]},
                {"$set": {"outcomes": new_outcomes}}
            )
    return doc

@api.get("/students/{sid}/progress")
async def get_student_progress(sid: str, user: dict = Depends(get_current_user)):
    if user["role"] == "student" and user.get("linked_student_id") != sid:
        raise HTTPException(403, "Forbidden")
    doc = await sync_student_progress(sid)
    return clean(doc)

@api.put("/students/{sid}/progress")
async def update_student_progress(sid: str, body: ProgressOutcomesIn, user: dict = Depends(require_roles("admin", "staff"))):
    doc = await db.student_progress.find_one({"student_id": sid})
    if not doc:
        raise HTTPException(404, "Not found")
        
    now_str = iso(now_utc())
    for o in body.outcomes:
        if o.completed and not o.completed_date:
            o.completed_date = now_str
        elif not o.completed:
            o.completed_date = None
            
    outcomes_dict = [o.model_dump() for o in body.outcomes]
    await db.student_progress.update_one(
        {"_id": doc["_id"]},
        {"$set": {"outcomes": outcomes_dict, "updated_at": now_str}}
    )
    await db.students.update_one(
        {"_id": sid},
        {"$set": {"progress_updated_at": now_str}}
    )
    doc["outcomes"] = outcomes_dict
    return clean(doc)

@api.get("/reports/monthly-progress")
async def get_monthly_progress(user: dict = Depends(require_roles("admin", "staff"))):
    now = datetime.now(timezone.utc)
    current_month_str = now.strftime("%Y-%m")
    
    docs = await db.student_progress.find({}).to_list(length=None)
    results = []
    for p in docs:
        outcomes = p.get("outcomes", [])
        progressed = any(o.get("completed_date", "").startswith(current_month_str) for o in outcomes)
        if progressed:
            student = await db.students.find_one({"_id": p["student_id"]})
            if student:
                results.append({
                    "id": student["_id"],
                    "name": student.get("name"),
                    "phone": student.get("phone"),
                    "parent_phone": student.get("parent_phone"),
                    "level": student.get("level")
                })
    return results

@api.get("/public/progress/{sid}")
async def get_public_progress(sid: str):
    student = await db.students.find_one({"_id": sid})
    if not student:
        raise HTTPException(404, "Not found")
    progress = await sync_student_progress(sid)
    outcomes = [o for o in progress.get("outcomes", []) if o.get("completed")]
    
    inst = None
    if student.get("institute_id"):
        inst = await db.institutes.find_one({"_id": student["institute_id"]})

    return {
        "student_name": student["name"],
        "level": student["level"],
        "institute_name": inst.get("name") if inst else student.get("institute_name"),
        "institute_logo": inst.get("logo_url") if inst else None,
        "outcomes": outcomes
    }

@api.get("/progress/outcomes")
async def list_progress_outcomes(user: dict = Depends(require_roles("admin", "staff"))):
    template = get_progress_template()
    return template


def set_auth_cookie(resp: Response, token: str):
    resp.set_cookie("access_token", token, httponly=True, secure=True, samesite="none",
                    max_age=3153600000, path="/")

@api.post("/auth/login")
async def login(body: LoginBody, response: Response):
    email = body.email.lower().strip()
    user = await db.users.find_one({"email": email})
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Invalid credentials")
    token = make_token(user["_id"], user["role"])
    set_auth_cookie(response, token)
    return {"token": token, "user": clean(user)}

@api.post("/public/enroll")
async def public_register(body: RegistrationIn):
    doc = {
        "_id": str(uuid.uuid4()),
        "name": body.parent_name,
        "phone": body.contact_number,
        "email": "",
        "source": "Registration Form",
        "stage": "new",
        "notes": f"Child: {body.child_name}\nDOB: {body.child_dob}\nClass: {body.child_class}\nExperience: {body.child_experience}",
        "next_follow_up": None,
        "tags": ["Online Registration"],
        "created_at": iso(now_utc()),
        "updated_at": iso(now_utc())
    }
    await db.leads.insert_one(doc)
    
    # Notify admins
    admins = await db.users.find({"role": "admin"}).to_list(None)
    admin_ids = [a["_id"] for a in admins]
    subs = await db.push_subscriptions.find({"user_id": {"$in": admin_ids}}).to_list(None)
    for sub in subs:
        try:
            webpush(
                subscription_info=sub["subscription"],
                data=f"New Registration: {body.child_name} (Parent: {body.parent_name})",
                vapid_private_key=VAPID_PRIVATE_KEY,
                vapid_claims=VAPID_CLAIMS
            )
        except WebPushException:
            pass
                
    return {"message": "Registration submitted successfully", "id": doc["_id"]}

@api.post("/public/feedback/{sid}")
async def submit_feedback(sid: str, body: FeedbackIn):
    student = await db.students.find_one({"_id": sid})
    if not student:
        raise HTTPException(404, "Student not found")
    
    doc = {
        "_id": str(uuid.uuid4()),
        "student_id": sid,
        "student_name": student.get("name", "Unknown"),
        "satisfaction": body.satisfaction,
        "pacing": body.pacing,
        "suggestions": body.suggestions,
        "created_at": iso(now_utc())
    }
    await db.feedback.insert_one(doc)
    return {"status": "success"}

@api.get("/feedback")
async def get_all_feedback(user: dict = Depends(require_roles("admin", "staff"))):
    cursor = db.feedback.find({}).sort("created_at", -1)
    results = await cursor.to_list(length=1000)
    return [clean(r) for r in results]

@api.post("/auth/logout")
async def logout(response: Response):
    response.delete_cookie("access_token", path="/")
    return {"ok": True}

@api.get("/auth/me")
async def me(user: dict = Depends(get_current_user)):
    return clean(user)

@api.patch("/auth/me")
async def update_my_profile(body: ProfileUpdate, user: dict = Depends(get_current_user)):
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return clean(user)
        
    if "password" in updates:
        updates["password_hash"] = bcrypt.hashpw(updates.pop("password").encode(), bcrypt.gensalt()).decode()
        
    await db.users.update_one({"_id": user["_id"]}, {"$set": updates})
    updated_user = await db.users.find_one({"_id": user["_id"]})
    return clean(updated_user)


def redact_fee_fields(doc: dict, role: str) -> dict:
    if role == "staff":
        doc.pop("monthly_fee", None)
        doc.pop("fee_amount", None)
        doc.pop("fee_type", None)
    return doc


DEFAULT_PAYMENT_DETAILS = {
    "account_name": "The Chess Lifestyle",
    "upi_id": "ankushjainr2@ybl",
    "bank_name": "",
    "account_number": "",
    "ifsc_code": "",
    "qr_code_url": "/tcl_upi_qr.png",
    "notes": "Please scan the QR code to complete your payment instantly.",
}

async def get_default_payment_details() -> dict:
    doc = await db.settings.find_one({"_id": "default_payment_details"})
    res = dict(DEFAULT_PAYMENT_DETAILS)
    if doc:
        for k, v in doc.items():
            if k != "_id" and v is not None:
                res[k] = v
    return res

def resolve_institute_payment_details(inst: Optional[dict], default_pay: dict) -> dict:
    if inst and inst.get("has_custom_payment_details") and inst.get("payment_details"):
        custom = dict(inst["payment_details"])
        custom["is_custom"] = True
        custom["source"] = inst.get("name") or "Institution"
        return custom
    res = dict(default_pay)
    res["is_custom"] = False
    res["source"] = "Default (The Chess Lifestyle)"
    return res

async def _enrich_student(doc: dict, role: str, inst_map: Optional[dict] = None, default_pay: Optional[dict] = None, cur_pay_map: Optional[dict] = None, prog_map: Optional[dict] = None, acc_map: Optional[dict] = None, include_heavy: bool = True) -> dict:
    c = clean(doc)
    sid = str(c.get("id") or doc.get("_id"))
    iid = c.get("institute_id")
    inst = None
    if iid:
        if inst_map is not None:
            inst = inst_map.get(iid)
        else:
            inst = await db.institutes.find_one({"_id": iid})
        if inst:
            if include_heavy:
                c["institute_logo"] = inst.get("logo_url")
            if not c.get("institute_name"):
                c["institute_name"] = inst.get("name")
    
    if include_heavy:
        if default_pay is None:
            default_pay = await get_default_payment_details()
        c["payment_details"] = resolve_institute_payment_details(inst, default_pay)

    # Progress updated timestamp (already indexed and maintained directly on student doc)
    if not c.get("progress_updated_at"):
        if prog_map is not None:
            if prog_map.get(sid):
                c["progress_updated_at"] = prog_map.get(sid)
        else:
            p = await db.student_progress.find_one({"student_id": sid}, {"updated_at": 1})
            if p and p.get("updated_at"):
                c["progress_updated_at"] = p.get("updated_at")

    # Current month fee receipt status
    now_dt = now_utc()
    cur_year = now_dt.year
    cur_month = now_dt.month
    if cur_pay_map is not None:
        p = cur_pay_map.get(sid)
    else:
        p = await db.payments.find_one({"student_id": sid, "year": cur_year, "month": cur_month})
    
    if p:
        status_val = p.get("status", "unpaid")
        c["is_fee_paid_this_month"] = (status_val == "paid")
        c["current_month_fee"] = {
            "status": status_val,
            "amount": p.get("amount", 0),
            "paid_date": p.get("paid_date"),
            "year": cur_year,
            "month": cur_month,
        }
    else:
        c["is_fee_paid_this_month"] = False
        c["current_month_fee"] = {
            "status": "unpaid",
            "amount": c.get("fee_amount") or c.get("monthly_fee") or 0,
            "paid_date": None,
            "year": cur_year,
            "month": cur_month,
        }

    # Portal user account status
    if acc_map is not None:
        c["has_account"] = sid in acc_map
        c["account_email"] = acc_map.get(sid)
    else:
        acc = await db.users.find_one({"role": "student", "linked_student_id": sid})
        c["has_account"] = bool(acc)
        c["account_email"] = acc.get("email") if acc else None

    return redact_fee_fields(c, role)


@api.get("/students")
async def list_students(institute_id: Optional[str] = None, user: dict = Depends(get_current_user)):
    if user["role"] == "student":
        sid = user.get("linked_student_id")
        if not sid: return []
        docs = await db.students.find({"_id": sid}).to_list(1)
    elif user["role"] == "institute":
        iid = user.get("linked_institute_id")
        if not iid: return []
        docs = await db.students.find({"institute_id": iid}).to_list(1000)
    else:
        q = {}
        if institute_id:
            if institute_id == "unassigned":
                q["$or"] = [{"institute_id": None}, {"institute_id": ""}, {"institute_id": {"$exists": False}}]
            else:
                q["institute_id"] = institute_id
        docs = await db.students.find(q).to_list(1000)
    include_heavy = (user["role"] == "student")
    inst_proj = {"_id": 1, "name": 1, "logo_url": 1, "has_custom_payment_details": 1, "payment_details": 1} if include_heavy else {"_id": 1, "name": 1}
    insts = await db.institutes.find({}, inst_proj).to_list(1000)
    inst_map = {str(i["_id"]): i for i in insts}
    default_pay = await get_default_payment_details() if include_heavy else None
    now_dt = now_utc()
    cur_payments = await db.payments.find({"year": now_dt.year, "month": now_dt.month}).to_list(2000)
    cur_pay_map = {str(p["student_id"]): p for p in cur_payments}

    missing_prog_sids = [str(d["_id"]) for d in docs if not d.get("progress_updated_at")]
    prog_map = {}
    if missing_prog_sids:
        prog_docs = await db.student_progress.find(
            {"student_id": {"$in": missing_prog_sids}},
            {"student_id": 1, "updated_at": 1}
        ).to_list(2000)
        prog_map = {str(p["student_id"]): p.get("updated_at") for p in prog_docs if p.get("updated_at")}

    accounts = await db.users.find({"role": "student", "linked_student_id": {"$ne": None}}, {"linked_student_id": 1, "email": 1}).to_list(2000)
    acc_map = {str(a["linked_student_id"]): a.get("email") for a in accounts if a.get("linked_student_id")}

    enriched = [
        await _enrich_student(
            d, user["role"], inst_map, default_pay, cur_pay_map, prog_map, acc_map, include_heavy=include_heavy
        )
        for d in docs
    ]
    # Arrange students whose progress was updated recently on the top
    enriched.sort(key=lambda s: (s.get("name") or "").lower())
    enriched.sort(key=lambda s: s.get("progress_updated_at") or "", reverse=True)
    return enriched

@api.post("/students")
async def create_student(body: StudentIn, user: dict = Depends(require_roles("admin", "staff"))):
    data = body.model_dump()
    if user["role"] == "staff":
        data.pop("monthly_fee", None)
        data.pop("fee_amount", None)
        data.pop("fee_type", None)
    if data.get("institute_id") and not data.get("institute_name"):
        inst = await db.institutes.find_one({"_id": data["institute_id"]})
        if inst:
            data["institute_name"] = inst["name"]
    doc = {"_id": str(uuid.uuid4()), **data,
           "joined_date": iso(now_utc()), "created_at": iso(now_utc())}
    await db.students.insert_one(doc)
    return await _enrich_student(doc, user["role"])

@api.get("/students/{sid}")
async def get_student(sid: str, user: dict = Depends(get_current_user)):
    if user["role"] == "student" and user.get("linked_student_id") != sid:
        raise HTTPException(403, "Forbidden")
    doc = await db.students.find_one({"_id": sid})
    if not doc:
        raise HTTPException(404, "Not found")
    if user["role"] == "institute" and doc.get("institute_id") != user.get("linked_institute_id"):
        raise HTTPException(403, "Access denied")
    return await _enrich_student(doc, user["role"])

@api.patch("/students/{sid}")
async def update_student(sid: str, body: StudentUpdate, user: dict = Depends(require_roles("admin", "staff", "student"))):
    if user["role"] == "student":
        if user.get("linked_student_id") != sid:
            raise HTTPException(403, "Forbidden")
        allowed = {"lichess_username", "chesscom_username"}
        updates = {k: v for k, v in body.model_dump().items() if v is not None and k in allowed}
    else:
        updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if user["role"] == "staff":
        updates.pop("monthly_fee", None)
        updates.pop("fee_amount", None)
        updates.pop("fee_type", None)
    if "institute_id" in updates:
        if updates["institute_id"]:
            inst = await db.institutes.find_one({"_id": updates["institute_id"]})
            updates["institute_name"] = inst["name"] if inst else ""
        else:
            updates["institute_id"] = None
            updates["institute_name"] = ""
    if updates:
        await db.students.update_one({"_id": sid}, {"$set": updates})
    doc = await db.students.find_one({"_id": sid})
    if not doc:
        raise HTTPException(404, "Not found")
    return redact_fee_fields(clean(doc), user["role"])

@api.delete("/students/{sid}")
async def delete_student(sid: str, user: dict = Depends(require_roles("admin"))):
    await db.students.delete_one({"_id": sid})
    return {"ok": True}

@api.post("/students/{sid}/account")
async def create_or_update_student_account(sid: str, body: AccountCreate, user: dict = Depends(require_roles("admin", "staff"))):
    student = await db.students.find_one({"_id": sid})
    if not student:
        raise HTTPException(404, "Student not found")

    email = (body.email or "").lower().strip()
    password = (body.password or "").strip()
    if not email or not password:
        raise HTTPException(400, "Email and password are required")

    pwd_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    existing_by_email = await db.users.find_one({"email": email})
    existing_by_sid = await db.users.find_one({"role": "student", "linked_student_id": sid})

    if existing_by_sid:
        if existing_by_email and str(existing_by_email["_id"]) != str(existing_by_sid["_id"]):
            raise HTTPException(400, "Email is already registered to another account")
        await db.users.update_one(
            {"_id": existing_by_sid["_id"]},
            {"$set": {
                "email": email,
                "name": student.get("name") or existing_by_sid.get("name"),
                "password_hash": pwd_hash,
                "updated_at": iso(now_utc())
            }}
        )
        user_id = str(existing_by_sid["_id"])
    elif existing_by_email:
        if existing_by_email.get("linked_student_id") and str(existing_by_email["linked_student_id"]) != sid:
            raise HTTPException(400, "Email is already registered to another account")
        await db.users.update_one(
            {"_id": existing_by_email["_id"]},
            {"$set": {
                "role": "student",
                "linked_student_id": sid,
                "name": student.get("name") or existing_by_email.get("name"),
                "password_hash": pwd_hash,
                "updated_at": iso(now_utc())
            }}
        )
        user_id = str(existing_by_email["_id"])
    else:
        user_doc = {
            "_id": str(uuid.uuid4()),
            "name": student.get("name", "Student"),
            "email": email,
            "password_hash": pwd_hash,
            "role": "student",
            "linked_student_id": sid,
            "created_at": iso(now_utc())
        }
        await db.users.insert_one(user_doc)
        user_id = user_doc["_id"]

    await db.students.update_one({"_id": sid}, {"$set": {"email": email}})
    return {"status": "ok", "message": "Account created successfully", "user_id": user_id}

@api.get("/students/{sid}/account")
async def get_student_account(sid: str, user: dict = Depends(require_roles("admin", "staff"))):
    student = await db.students.find_one({"_id": sid})
    if not student:
        raise HTTPException(404, "Student not found")
    account = await db.users.find_one({"role": "student", "linked_student_id": sid})
    if not account:
        return {"has_account": False, "account": None}
    return {
        "has_account": True,
        "account": {
            "id": str(account["_id"]),
            "name": account.get("name"),
            "email": account.get("email"),
            "created_at": account.get("created_at")
        }
    }


@api.get("/public/students/{sid}/form")
async def get_public_student_form(sid: str):
    doc = await db.students.find_one({"_id": sid})
    if not doc:
        raise HTTPException(404, "Student not found")
    return {
        "id": sid,
        "name": doc.get("name"),
        "dob": doc.get("dob"),
        "phone": doc.get("phone"),
        "grade": doc.get("grade"),
        "school": doc.get("school"),
        "father_occupation": doc.get("father_occupation"),
        "mother_occupation": doc.get("mother_occupation"),
        "hobby": doc.get("hobby"),
        "lichess_username": doc.get("lichess_username", ""),
        "chesscom_username": doc.get("chesscom_username", ""),
    }

@api.patch("/public/students/{sid}/form")
async def update_public_student_form(sid: str, body: StudentFormUpdate):
    doc = await db.students.find_one({"_id": sid})
    if not doc:
        raise HTTPException(404, "Student not found")
    
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if updates:
        await db.students.update_one({"_id": sid}, {"$set": updates})
    
    return {"ok": True}


def extract_topics_list(rec: dict) -> list[str]:
    topics = rec.get("topics")
    if isinstance(topics, list) and len(topics) > 0:
        return [str(t).strip() for t in topics if str(t).strip() and str(t).strip() != "Class"]
    raw = (rec.get("topic") or "").strip()
    if not raw or raw == "Class":
        return []
    template_texts = sorted(
        {t["text"].strip() for t in get_progress_template() if t.get("text")},
        key=len,
        reverse=True,
    )
    found = []
    remaining = raw
    for text in template_texts:
        idx = remaining.find(text)
        if idx != -1:
            found.append((raw.find(text), text))
            remaining = (remaining[:idx] + " " + remaining[idx + len(text):]).strip()
    leftover = [p.strip() for p in remaining.split(",") if p.strip() and p.strip() != "Class"]
    if not found:
        return leftover
    found.sort(key=lambda x: x[0])
    return [t for _, t in found] + leftover


@api.get("/attendance")
async def list_attendance(
    student_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    user: dict = Depends(get_current_user)
):
    q = {}
    if user["role"] == "student":
        sid = user.get("linked_student_id")
        if not sid: return []
        q["student_id"] = sid
    elif user["role"] == "institute":
        iid = user.get("linked_institute_id")
        if not iid: return []
        inst_students = await db.students.find({"institute_id": iid}, {"_id": 1}).to_list(1000)
        sids = [s["_id"] for s in inst_students]
        if not sids: return []
        if student_id and student_id in sids:
            q["student_id"] = student_id
        else:
            q["student_id"] = {"$in": sids}
    elif student_id:
        q["student_id"] = student_id
        
    if start_date or end_date:
        date_q = {}
        if start_date:
            date_q["$gte"] = start_date
        if end_date:
            date_q["$lte"] = end_date
        q["date"] = date_q
        limit = 5000
    else:
        limit = 500

    docs = await db.attendance.find(q).sort("date", -1).to_list(limit)
    out = []
    for d in docs:
        c = clean(d)
        c["topics"] = extract_topics_list(d)
        out.append(c)
    return out

@api.post("/attendance")
async def mark_attendance(body: AttendanceIn, user: dict = Depends(require_roles("admin", "staff"))):
    topics_list = [t.strip() for t in (body.topics or []) if t.strip() and t.strip() != "Class"]
    if not topics_list and body.topic.strip() and body.topic.strip() != "Class":
        topics_list = [body.topic.strip()]
    is_placeholder = (not topics_list) and (body.topic.strip() in ("", "Class"))
    topic_str = ", ".join(topics_list) if topics_list else body.topic.strip()

    existing = await db.attendance.find_one({"student_id": body.student_id, "date": body.date})
    if existing:
        updates = {"status": body.status}
        if not is_placeholder:
            updates["topic"] = topic_str
            updates["topics"] = topics_list
        await db.attendance.update_one(
            {"_id": existing["_id"]},
            {"$set": updates}
        )
        doc = await db.attendance.find_one({"_id": existing["_id"]})
    else:
        doc = {
            "_id": str(uuid.uuid4()),
            **body.model_dump(),
            "topic": topic_str,
            "topics": topics_list,
            "created_at": iso(now_utc())
        }
        await db.attendance.insert_one(doc)
    
    # Automatically reactivate student as soon as present/late is marked for them
    if body.status in ["present", "late"]:
        await db.students.update_one(
            {"_id": body.student_id},
            {"$set": {"status": "active", "updated_at": iso(now_utc())}}
        )
        await notify_student_attendance_marked(body.student_id, body.date, body.status, body.topic)
    return clean(doc)

@api.delete("/attendance")
async def delete_attendance(student_id: str, date: str, user: dict = Depends(require_roles("admin", "staff"))):
    result = await db.attendance.delete_one({"student_id": student_id, "date": date})
    if result.deleted_count == 0:
        raise HTTPException(404, "Not found")
    return {"ok": True}


@api.get("/payments")
async def list_payments(student_id: Optional[str] = None, year: Optional[int] = None, month: Optional[int] = None, user: dict = Depends(get_current_user)):
    if user["role"] == "staff":
        return []
    q = {}
    if user["role"] == "student":
        sid = user.get("linked_student_id")
        if not sid: return []
        q["student_id"] = sid
    elif user["role"] == "institute":
        iid = user.get("linked_institute_id")
        if not iid: return []
        inst_students = await db.students.find({"institute_id": iid}, {"_id": 1}).to_list(1000)
        sids = [s["_id"] for s in inst_students]
        if not sids: return []
        if student_id and student_id in sids:
            q["student_id"] = student_id
        else:
            q["student_id"] = {"$in": sids}
    elif student_id:
        q["student_id"] = student_id
    if year:
        q["year"] = year
    if month:
        q["month"] = month
    docs = await db.payments.find(q).sort([("year", -1), ("month", -1)]).to_list(10000)
    return [clean(d) for d in docs]

@api.post("/payments")
async def create_payment(body: PaymentIn, user: dict = Depends(require_roles("admin"))):
    if body.amount < 0:
        raise HTTPException(400, "Payment amount cannot be negative")
    if body.month < 1 or body.month > 12:
        raise HTTPException(400, "Invalid month")

    existing = await db.payments.find_one({"student_id": body.student_id, "year": body.year, "month": body.month})
    if existing:
        if existing.get("status") == "unpaid":
            updates = {
                "amount": body.amount,
                "status": body.status,
                "method": body.method,
                "paid_date": body.paid_date or (iso(now_utc()) if body.status == "paid" else None),
                "notes": body.notes if body.notes is not None else existing.get("notes", ""),
                "updated_at": iso(now_utc())
            }
            await db.payments.update_one({"_id": existing["_id"]}, {"$set": updates})
            doc = await db.payments.find_one({"_id": existing["_id"]})
            
            if body.status == "paid":
                student = await db.students.find_one({"_id": doc["student_id"]})
                if student and student.get("status") in ["on hold", "inactive"]:
                    await db.students.update_one({"_id": student["_id"]}, {"$set": {"status": "active"}})
                student_name = student["name"] if student else "Unknown Student"
                month_name = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][doc["month"]-1]
                t_doc = {
                    "_id": str(uuid.uuid4()),
                    "type": "income",
                    "category": "Fee Income",
                    "amount": float(doc["amount"]),
                    "description": f"Fees from {student_name} - {month_name} {doc['year']}" + (f" ({body.notes})" if body.notes else ""),
                    "date": (body.paid_date or iso(now_utc()))[:10],
                    "created_at": iso(now_utc())
                }
                await db.transactions.insert_one(t_doc)
            return clean(doc)
        else:
            raise HTTPException(400, f"Fee payment of ₹{int(existing.get('amount', 0))} is already recorded as paid for this student in {body.month}/{body.year}")

    paid_date = body.paid_date or (iso(now_utc()) if body.status == "paid" else None)
    doc = {
        "_id": str(uuid.uuid4()),
        **body.model_dump(),
        "paid_date": paid_date,
        "created_at": iso(now_utc())
    }
    await db.payments.insert_one(doc)

    if doc.get("status") == "paid":
        student = await db.students.find_one({"_id": doc["student_id"]})
        if student and student.get("status") in ["on hold", "inactive"]:
            await db.students.update_one({"_id": student["_id"]}, {"$set": {"status": "active"}})
        student_name = student["name"] if student else "Unknown Student"
        month_name = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][doc["month"]-1]
        t_doc = {
            "_id": str(uuid.uuid4()),
            "type": "income",
            "category": "Fee Income",
            "amount": float(doc["amount"]),
            "description": f"Fees from {student_name} - {month_name} {doc['year']}" + (f" ({body.notes})" if body.notes else ""),
            "date": (paid_date or iso(now_utc()))[:10],
            "created_at": iso(now_utc())
        }
        await db.transactions.insert_one(t_doc)

    return clean(doc)

@api.post("/payments/generate")
async def generate_payments(body: Optional[GeneratePaymentsIn] = Body(None), user: dict = Depends(require_roles("admin"))):
    now = datetime.now()
    cur_year = (body.year if body and body.year else None) or now.year
    cur_month = (body.month if body and body.month else None) or now.month
    
    q = {"status": "active"}
    inst_name = "All Institutions"
    if body and body.institute_id:
        if body.institute_id == "unassigned":
            q["$or"] = [{"institute_id": None}, {"institute_id": ""}, {"institute_id": {"$exists": False}}]
            inst_name = "Direct Enrollment"
        elif body.institute_id != "all":
            q["institute_id"] = body.institute_id
            inst = await db.institutes.find_one({"_id": body.institute_id})
            inst_name = inst["name"] if inst else "Selected Institution"

    students = await db.students.find(q).to_list(None)
    generated = 0
    skipped_existing = 0
    for s in students:
        existing = await db.payments.find_one({"student_id": s["_id"], "year": cur_year, "month": cur_month})
        if not existing:
            # Determine fee amount based on fee_type
            fee_type = s.get("fee_type", "monthly")
            fee_amount = s.get("fee_amount", s.get("monthly_fee", 0))
            
            amount_to_charge = 0
            if fee_type == "per_class":
                # count classes attended this month
                month_start = f"{cur_year}-{cur_month:02d}-01"
                next_month = cur_month + 1 if cur_month < 12 else 1
                next_year = cur_year if cur_month < 12 else cur_year + 1
                month_end = f"{next_year}-{next_month:02d}-01"
                
                attendances = await db.attendance.find({
                    "student_id": s["_id"],
                    "status": "present",
                    "date": {"$gte": month_start, "$lt": month_end}
                }).to_list(None)
                amount_to_charge = len(attendances) * fee_amount
            else:
                amount_to_charge = fee_amount
            
            if amount_to_charge > 0:
                doc = {
                    "_id": str(uuid.uuid4()),
                    "student_id": s["_id"],
                    "year": cur_year,
                    "month": cur_month,
                    "amount": amount_to_charge,
                    "status": "unpaid",
                    "method": "",
                    "created_at": iso(now_utc())
                }
                await db.payments.insert_one(doc)
                generated += 1
        else:
            skipped_existing += 1
            
    return {
        "generated": generated,
        "skipped_existing": skipped_existing,
        "total_students": len(students),
        "institute_name": inst_name,
        "month": cur_month,
        "year": cur_year
    }


@api.patch("/payments/{pid}")
async def update_payment(pid: str, body: PaymentUpdate, user: dict = Depends(require_roles("admin"))):
    if body.amount is not None and body.amount < 0:
        raise HTTPException(400, "Payment amount cannot be negative")
    
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    
    payment = await db.payments.find_one({"_id": pid})
    if not payment:
        raise HTTPException(404, "Not found")
    was_unpaid = payment.get("status") != "paid"

    if updates.get("status") == "paid" and not updates.get("paid_date"):
        updates["paid_date"] = iso(now_utc())
    
    if updates:
        await db.payments.update_one({"_id": pid}, {"$set": updates})
    
    doc = await db.payments.find_one({"_id": pid})
    
    # Sync with Tally if marked paid
    if was_unpaid and doc.get("status") == "paid":
        student = await db.students.find_one({"_id": doc["student_id"]})
        if student and student.get("status") in ["on hold", "inactive"]:
            await db.students.update_one({"_id": student["_id"]}, {"$set": {"status": "active"}})
            
        student_name = student["name"] if student else "Unknown Student"
        month_name = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][doc["month"]-1]
        t_doc = {
            "_id": str(uuid.uuid4()),
            "type": "income",
            "category": "Fee Income",
            "amount": float(doc["amount"]),
            "description": f"Fees from {student_name} - {month_name} {doc['year']}",
            "date": iso(now_utc())[:10],
            "created_at": iso(now_utc())
        }
        await db.transactions.insert_one(t_doc)

    return clean(doc)

@api.delete("/payments/{pid}")
async def delete_payment(pid: str, user: dict = Depends(require_roles("admin"))):
    await db.payments.delete_one({"_id": pid})
    return {"ok": True}


@api.get("/leads")
async def list_leads(user: dict = Depends(require_roles("admin", "staff"))):
    docs = await db.leads.find().sort("created_at", -1).to_list(1000)
    return [clean(d) for d in docs]

@api.post("/leads")
async def create_lead(body: LeadIn, user: dict = Depends(require_roles("admin", "staff"))):
    doc = {"_id": str(uuid.uuid4()), **body.model_dump(), "call_logs": [],
           "created_at": iso(now_utc())}
    await db.leads.insert_one(doc)
    return clean(doc)

@api.get("/leads/{lid}")
async def get_lead(lid: str, user: dict = Depends(require_roles("admin", "staff"))):
    doc = await db.leads.find_one({"_id": lid})
    if not doc:
        raise HTTPException(404, "Not found")
    return clean(doc)

@api.patch("/leads/{lid}")
async def update_lead(lid: str, body: LeadUpdate, user: dict = Depends(require_roles("admin", "staff"))):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if updates:
        await db.leads.update_one({"_id": lid}, {"$set": updates})
    doc = await db.leads.find_one({"_id": lid})
    if not doc:
        raise HTTPException(404, "Not found")
    return clean(doc)

@api.post("/leads/{lid}/convert")
async def convert_lead(lid: str, body: StudentIn, user: dict = Depends(require_roles("admin", "staff"))):
    doc = await db.leads.find_one({"_id": lid})
    if not doc:
        raise HTTPException(404, "Not found")
        
    student_doc = {"_id": str(uuid.uuid4()), **body.model_dump(),
                   "joined_date": iso(now_utc()), "created_at": iso(now_utc())}
    await db.students.insert_one(student_doc)
    
    if body.email:
        existing = await db.users.find_one({"email": body.email})
        if not existing:
            pwd_hash = bcrypt.hashpw("chess123".encode(), bcrypt.gensalt()).decode()
            user_doc = {
                "_id": str(uuid.uuid4()),
                "name": body.name,
                "email": body.email,
                "password_hash": pwd_hash,
                "role": "student",
                "linked_student_id": student_doc["_id"],
                "created_at": iso(now_utc())
            }
            await db.users.insert_one(user_doc)
            
    await db.leads.update_one({"_id": lid}, {"$set": {"stage": "enrolled", "updated_at": iso(now_utc())}})
    return {"status": "ok", "student_id": student_doc["_id"]}

@api.delete("/leads/{lid}")
async def delete_lead(lid: str, user: dict = Depends(require_roles("admin"))):
    await db.leads.delete_one({"_id": lid})
    return {"ok": True}

@api.post("/leads/{lid}/calls")
async def add_call_log(lid: str, body: CallLogIn, user: dict = Depends(require_roles("admin", "staff"))):
    call = {"id": str(uuid.uuid4()), "outcome": body.outcome,
            "remarks": body.remarks, "date": iso(now_utc())}
    updates = {"$push": {"call_logs": {"$each": [call], "$position": 0}}}
    if body.next_follow_up:
        updates["$set"] = {"next_follow_up": body.next_follow_up}
    await db.leads.update_one({"_id": lid}, updates)
    doc = await db.leads.find_one({"_id": lid})
    return clean(doc)


@api.get("/alerts")
async def alerts(user: dict = Depends(require_roles("admin", "staff", "student"))):
    if user.get("role") == "student":
        sid = user.get("linked_student_id")
        if not sid and user.get("email"):
            st = await db.students.find_one({"email": user.get("email")})
            if st:
                sid = st["_id"]

        alerts_list = []
        today_str = date.today().isoformat()

        # 1. Live attendance record for today if marked present/late
        if sid:
            today_att = await db.attendance.find_one({
                "student_id": sid,
                "date": today_str,
                "status": {"$in": ["present", "late"]}
            })
            if today_att:
                status_label = "present" if today_att.get("status") == "present" else "late (present)"
                topic_str = f" ({today_att.get('topic')})" if today_att.get('topic') else ""
                alerts_list.append({
                    "id": f"att-{today_att['_id']}",
                    "type": "attendance",
                    "severity": "low",
                    "title": "Attendance Marked",
                    "message": f"You have been marked {status_label} for today{topic_str}!",
                    "date": today_att.get("date"),
                })

        # 2. Stored notifications from db.notifications (e.g. recent attendances or alerts)
        stored_notifs = await db.notifications.find({
            "user_id": user["_id"],
            "read": {"$ne": True}
        }).sort("created_at", -1).to_list(15)

        for n in stored_notifs:
            if n.get("type") == "attendance" and n.get("date") == today_str:
                continue
            alerts_list.append({
                "id": n["_id"],
                "type": n.get("type", "attendance"),
                "severity": "low",
                "title": n.get("title", "Attendance Marked"),
                "message": n.get("message", "You have been marked present!"),
                "date": n.get("date"),
            })

        # 3. Pending homework / tasks for this student
        task_queries = [{"assignee": "all_students"}]
        if sid:
            task_queries.append({"assignee": sid})
            student_batches = await db.batches.find({"student_ids": sid}).to_list(None)
            if student_batches:
                task_queries.append({"assignee": {"$in": [b["_id"] for b in student_batches]}})

        pending_tasks = await db.tasks.find({
            "status": "pending",
            "$or": task_queries
        }).to_list(20)

        for t in pending_tasks:
            alerts_list.append({
                "id": t["_id"],
                "type": "task",
                "severity": "medium",
                "title": f"Task: {t['title']}",
                "message": t.get("description", "You have a pending task.") or "You have a pending task.",
                "task_id": t["_id"],
            })

        return alerts_list

    today = date.today()
    cur_month, cur_year = today.month, today.year
    alerts_list = []

    students = await db.students.find({"status": "active"}, {"_id": 1, "name": 1, "dob": 1}).to_list(1000)
    student_map = {str(s["_id"]): s for s in students}

    if user["role"] == "admin":
        unpaid = await db.payments.find({
            "year": cur_year, "month": cur_month,
            "status": {"$in": ["unpaid", "overdue"]}
        }).to_list(500)
        missing_sids = [p["student_id"] for p in unpaid if str(p["student_id"]) not in student_map]
        if missing_sids:
            extra_students = await db.students.find({"_id": {"$in": missing_sids}}, {"_id": 1, "name": 1}).to_list(500)
            for es in extra_students:
                student_map[str(es["_id"])] = es
        for p in unpaid:
            s = student_map.get(str(p["student_id"]))
            if s:
                alerts_list.append({
                    "id": p["_id"], "type": "unpaid_fee",
                    "severity": "high" if p["status"] == "overdue" else "medium",
                    "title": f"Unpaid fee: {s['name']}",
                    "message": f"Rs.{p['amount']} pending for {today.strftime('%B %Y')}",
                    "student_id": s["_id"],
                })

        leads = await db.leads.find({"next_follow_up": {"$ne": None}}).to_list(500)
        for l in leads:
            if l["stage"] in ("enrolled", "not_interested"):
                continue
            try:
                fu = date.fromisoformat(l["next_follow_up"])
            except Exception:
                continue
            if fu <= today:
                days_late = (today - fu).days
                alerts_list.append({
                    "id": l["_id"], "type": "lead_followup",
                    "severity": "high" if days_late > 0 else "medium",
                    "title": f"Call {l['name']}",
                    "message": f"Follow-up {'overdue by ' + str(days_late) + ' day(s)' if days_late > 0 else 'due today'} — {l['stage'].replace('_',' ')}",
                    "lead_id": l["_id"],
                })

        # Alert for new online registrations
        new_leads = await db.leads.find({"stage": "new"}).to_list(500)
        for l in new_leads:
            alerts_list.append({
                "id": l["_id"], "type": "lead_followup",
                "severity": "high",
                "title": f"New Registration: {l['name']}",
                "message": "A new student registered online. Follow up now!",
                "lead_id": l["_id"],
            })

        from_date = (today - timedelta(days=14)).isoformat()
        active_sids = [s["_id"] for s in students]
        if active_sids:
            absence_counts = await db.attendance.aggregate([
                {"$match": {"student_id": {"$in": active_sids}, "status": "absent", "date": {"$gte": from_date}}},
                {"$group": {"_id": "$student_id", "count": {"$sum": 1}}},
                {"$match": {"count": {"$gte": 3}}},
            ]).to_list(500)
            for ac in absence_counts:
                s = student_map.get(str(ac["_id"]))
                if s:
                    alerts_list.append({
                        "id": s["_id"], "type": "attendance",
                        "severity": "medium",
                        "title": f"{s['name']} missing classes",
                        "message": f"{ac['count']} absences in last 14 days",
                        "student_id": s["_id"],
                    })

    # Upcoming birthdays (today + next 7 days)
    for s in students:
        dob_str = s.get("dob")
        if not dob_str:
            continue
        try:
            dob_d = date.fromisoformat(dob_str)
        except Exception:
            continue
        # Next occurrence of this birthday
        try:
            bday_this_year = date(today.year, dob_d.month, dob_d.day)
        except ValueError:
            bday_this_year = date(today.year, dob_d.month, 28)
        if bday_this_year < today:
            try:
                bday_this_year = date(today.year + 1, dob_d.month, dob_d.day)
            except ValueError:
                bday_this_year = date(today.year + 1, dob_d.month, 28)
        days_to = (bday_this_year - today).days
        if days_to <= 7:
            turning = bday_this_year.year - dob_d.year
            if days_to == 0:
                msg = f"Birthday today — turns {turning}. Send a wish!"
                sev = "high"
            else:
                msg = f"Birthday in {days_to} day{'s' if days_to != 1 else ''} ({bday_this_year.isoformat()}) — turns {turning}."
                sev = "medium" if days_to <= 3 else "low"
            alerts_list.append({
                "id": f"bday-{s['_id']}", "type": "birthday",
                "severity": sev,
                "title": f"{s['name']}'s birthday",
                "message": msg,
                "student_id": s["_id"],
            })


    # Pending Tasks
    if user["role"] == "admin":
        pending_tasks = await db.tasks.find({"status": "pending"}).to_list(500)
    else:
        pending_tasks = await db.tasks.find({"status": "pending", "assignee": {"$in": [user["_id"], "all_staff"]}}).to_list(500)
        
    for t in pending_tasks:
        alerts_list.append({
            "id": t["_id"], "type": "task",
            "severity": "medium",
            "title": f"Task: {t['title']}",
            "message": t.get("description", "You have a pending task.") or "You have a pending task.",
            "task_id": t["_id"],
        })

    return alerts_list

@api.get("/stats")
async def stats(user: dict = Depends(require_roles("admin", "staff"))):
    today = date.today()
    total_students = await db.students.count_documents({"status": "active"})
    total_leads = await db.leads.count_documents({})
    hot_leads = await db.leads.count_documents({"stage": {"$in": ["contacted", "trial_scheduled", "trial_done"]}})
    
    cur_year, cur_month = today.year, today.month
    month_payments = await db.payments.find({"year": cur_year, "month": cur_month}).to_list(2000)
    
    paid_payments = [p for p in month_payments if p.get("status") == "paid"]
    unpaid_payments = [p for p in month_payments if p.get("status") in ["unpaid", "overdue"]]
    
    revenue = sum(p.get("amount", 0) for p in paid_payments)
    unpaid_amount = sum(p.get("amount", 0) for p in unpaid_payments)

    all_sids = list(set([p["student_id"] for p in month_payments]))
    students_docs = await db.students.find({"_id": {"$in": all_sids}}).to_list(len(all_sids) + 10)
    students_by_id = {str(s["_id"]): s for s in students_docs}
    
    paid_students = []
    for p in paid_payments:
        st = students_by_id.get(p["student_id"], {})
        paid_students.append({
            "student_id": p["student_id"],
            "name": st.get("name", "Student"),
            "institute_name": st.get("institute_name", ""),
            "amount": p.get("amount", 0),
            "paid_date": p.get("paid_date"),
            "status": "paid",
        })
    
    unpaid_students = []
    for p in unpaid_payments:
        st = students_by_id.get(p["student_id"], {})
        unpaid_students.append({
            "student_id": p["student_id"],
            "name": st.get("name", "Student"),
            "institute_name": st.get("institute_name", ""),
            "amount": p.get("amount", 0),
            "phone": st.get("parent_phone") or st.get("phone") or "",
            "status": p.get("status", "unpaid"),
        })

    funnel = {"new": 0, "contacted": 0, "trial_scheduled": 0, "trial_done": 0, "enrolled": 0, "not_interested": 0}
    async for l in db.leads.find({}, {"stage": 1}):
        funnel[l.get("stage", "new")] = funnel.get(l.get("stage", "new"), 0) + 1

    return {
        "total_students": total_students,
        "total_leads": total_leads,
        "hot_leads": hot_leads,
        "unpaid_count": len(unpaid_payments),
        "paid_count": len(paid_payments),
        "month_revenue": revenue,
        "unpaid_amount": unpaid_amount,
        "current_month_name": today.strftime("%B"),
        "current_year": cur_year,
        "paid_students": paid_students,
        "unpaid_students": unpaid_students,
        "funnel": funnel,
    }


async def seed_batches():
    if await db.batches.count_documents({}) > 0:
        return
    students = await db.students.find().to_list(200)
    if not students:
        return
    by_level = {"Beginner": [], "Intermediate": [], "Advanced": []}
    for s in students:
        by_level.setdefault(s.get("level", "Beginner"), []).append(s["_id"])
    presets = [
        {"name": "Beginner Evening", "level": "Beginner", "coach": "Priya Sharma",
         "student_ids": by_level.get("Beginner", []),
         "schedule": [{"day": "mon", "time": "17:00", "duration_min": 60},
                      {"day": "wed", "time": "17:00", "duration_min": 60},
                      {"day": "fri", "time": "17:00", "duration_min": 60}]},
        {"name": "Intermediate Evening", "level": "Intermediate", "coach": "Academy Admin",
         "student_ids": by_level.get("Intermediate", []),
         "schedule": [{"day": "tue", "time": "18:00", "duration_min": 75},
                      {"day": "thu", "time": "18:00", "duration_min": 75}]},
        {"name": "Advanced Weekend", "level": "Advanced", "coach": "Academy Admin",
         "student_ids": by_level.get("Advanced", []),
         "schedule": [{"day": "sat", "time": "10:00", "duration_min": 90},
                      {"day": "sun", "time": "10:00", "duration_min": 90}]},
    ]
    for p in presets:
        await db.batches.insert_one({
            "_id": str(uuid.uuid4()), **p, "notes": "",
            "created_at": iso(now_utc()),
        })
    logger.info("Batches seeded")


DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

def today_day_key() -> str:
    return DAY_KEYS[date.today().weekday()]


@api.get("/batches")
async def list_batches(institute_id: Optional[str] = None, user: dict = Depends(require_roles("admin", "staff", "institute"))):
    q = {}
    if user["role"] == "institute":
        iid = user.get("linked_institute_id")
        if iid:
            q["institute_id"] = iid
        else:
            return []
    elif institute_id:
        if institute_id == "unassigned":
            q["$or"] = [{"institute_id": None}, {"institute_id": ""}, {"institute_id": {"$exists": False}}]
        else:
            q["institute_id"] = institute_id
    docs = await db.batches.find(q).sort("name", 1).to_list(500)
    return [clean(d) for d in docs]

@api.post("/batches")
async def create_batch(body: BatchIn, user: dict = Depends(require_roles("admin", "staff"))):
    data = body.model_dump()
    if data.get("institute_id") and data.get("institute_id") != "none":
        inst = await db.institutes.find_one({"_id": data["institute_id"]})
        if inst:
            data["institute_name"] = inst["name"]
        else:
            data["institute_id"] = None
            data["institute_name"] = ""
    else:
        data["institute_id"] = None
        data["institute_name"] = ""
    doc = {"_id": str(uuid.uuid4()), **data, "created_at": iso(now_utc())}
    await db.batches.insert_one(doc)
    return clean(doc)

@api.get("/batches/{bid}")
async def get_batch(bid: str, user: dict = Depends(require_roles("admin", "staff", "institute"))):
    doc = await db.batches.find_one({"_id": bid})
    if not doc:
        raise HTTPException(404, "Batch not found")
    if user["role"] == "institute" and doc.get("institute_id") != user.get("linked_institute_id"):
        raise HTTPException(403, "Access denied")
    return clean(doc)

@api.patch("/batches/{bid}")
async def update_batch(bid: str, body: BatchUpdate, user: dict = Depends(require_roles("admin", "staff"))):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if "institute_id" in updates:
        if updates["institute_id"] and updates["institute_id"] != "none":
            inst = await db.institutes.find_one({"_id": updates["institute_id"]})
            updates["institute_name"] = inst["name"] if inst else ""
        else:
            updates["institute_id"] = None
            updates["institute_name"] = ""
    if updates:
        await db.batches.update_one({"_id": bid}, {"$set": updates})
    doc = await db.batches.find_one({"_id": bid})
    if not doc:
        raise HTTPException(404, "Not found")
    return clean(doc)

@api.delete("/batches/{bid}")
async def delete_batch(bid: str, user: dict = Depends(require_roles("admin"))):
    await db.batches.delete_one({"_id": bid})
    return {"ok": True}

@api.get("/batches/{bid}/outcomes")
async def get_batch_outcomes(bid: str, user: dict = Depends(require_roles("admin", "staff"))):
    batch = await db.batches.find_one({"_id": bid})
    if not batch:
        raise HTTPException(404, "Batch not found")
    student_ids = batch.get("student_ids", [])
    template = get_progress_template()
    
    # Fetch all student_progress for students in this batch
    progress_docs = await db.student_progress.find({"student_id": {"$in": student_ids}}).to_list(None)
    completed_by_student = {}
    for doc in progress_docs:
        sid = doc["student_id"]
        completed_by_student[sid] = {o.get("text") for o in doc.get("outcomes", []) if o.get("completed")}
    
    total_students = len(student_ids)
    outcomes = []
    for t in template:
        text = t["text"]
        completed_sids = [sid for sid in student_ids if text in completed_by_student.get(sid, set())]
        outcomes.append({
            "id": t["id"],
            "level": t["level"],
            "module": t["module"],
            "text": text,
            "completed_count": len(completed_sids),
            "total_students": total_students,
            "completed_all": total_students > 0 and len(completed_sids) == total_students,
        })
    return {"batch_id": bid, "total_students": total_students, "outcomes": outcomes}

@api.get("/batches/{bid}/attendance")
async def get_batch_attendance(bid: str, target_date: str, user: dict = Depends(require_roles("admin", "staff"))):
    """Return attendance state for each student in the batch for a specific date. Missing records default to 'present'."""
    batch = await db.batches.find_one({"_id": bid})
    if not batch:
        raise HTTPException(404, "Batch not found")
    records = await db.attendance.find({
        "student_id": {"$in": batch.get("student_ids", [])},
        "date": target_date,
    }).to_list(500)
    by_student = {r["student_id"]: r for r in records}
    result = []
    for sid in batch.get("student_ids", []):
        rec = by_student.get(sid)
        result.append({
            "student_id": sid,
            "status": rec["status"] if rec else None,  # null means not yet marked
            "topic": rec["topic"] if rec else "",
            "topics": extract_topics_list(rec) if rec else [],
        })
    return {"batch_id": bid, "date": target_date, "records": result}

@api.post("/batches/{bid}/attendance")
async def take_batch_attendance(bid: str, body: TakeAttendanceIn, user: dict = Depends(require_roles("admin", "staff"))):
    """Marks all students in the batch as 'present' by default, except those listed in absent_ids or late_ids.
    Automatically updates learning progress outcomes for all attending students."""
    batch = await db.batches.find_one({"_id": bid})
    if not batch:
        raise HTTPException(404, "Batch not found")
    absent = set(body.absent_ids)
    late = set(body.late_ids)
    student_ids = batch.get("student_ids", [])
    
    # 1. Determine topics to record
    topics_list = []
    if body.selected_outcome_texts:
        topics_list.extend([t.strip() for t in body.selected_outcome_texts if t.strip()])
    if body.custom_topics:
        topics_list.extend([t.strip() for t in body.custom_topics if t.strip()])
    
    if topics_list:
        combined_topic = ", ".join(topics_list)
    else:
        combined_topic = body.topic.strip()
        if combined_topic:
            topics_list = [combined_topic]
    
    # 2. Record attendance
    saved = 0
    attending_sids = []
    for sid in student_ids:
        if sid in absent:
            status = "absent"
        elif sid in late:
            status = "late"
            attending_sids.append(sid)
        else:
            status = "present"
            attending_sids.append(sid)
            
        existing = await db.attendance.find_one({"student_id": sid, "date": body.date})
        if existing:
            await db.attendance.update_one(
                {"_id": existing["_id"]},
                {"$set": {"status": status, "topic": combined_topic, "topics": topics_list, "batch_id": bid}}
            )
        else:
            await db.attendance.insert_one({
                "_id": str(uuid.uuid4()),
                "student_id": sid,
                "date": body.date,
                "status": status,
                "topic": combined_topic,
                "topics": topics_list,
                "batch_id": bid,
                "created_at": iso(now_utc()),
            })
        saved += 1

    # Automatically reactivate attending students who were on hold or inactive
    if attending_sids:
        await db.students.update_many(
            {"_id": {"$in": attending_sids}},
            {"$set": {"status": "active", "updated_at": iso(now_utc())}}
        )
        for sid in attending_sids:
            att_st = "late" if sid in late else "present"
            asyncio.create_task(notify_student_attendance_marked(sid, body.date, att_st, combined_topic))
        
    # 3. Automatically update learning progress outcomes for students who attended
    all_outcomes_to_complete = list(body.selected_outcome_texts or [])
    if not all_outcomes_to_complete and not body.custom_topics and body.topic:
        raw_topics = [t.strip() for t in body.topic.split(",") if t.strip()]
        all_outcomes_to_complete.extend(raw_topics)
        
    custom_topics_to_add = list(body.custom_topics or [])
    
    if attending_sids and (all_outcomes_to_complete or custom_topics_to_add):
        template = get_progress_template()
        template_by_text = {t["text"]: t for t in template}
        now_ts = iso(now_utc())
        
        for sid in attending_sids:
            doc = await sync_student_progress(sid)
            existing_outcomes = doc.get("outcomes", [])
            existing_by_text = {o.get("text"): o for o in existing_outcomes}
            modified = False
            
            # Mark selected learning progress outcomes as completed
            for o_text in all_outcomes_to_complete:
                if o_text in existing_by_text:
                    item = existing_by_text[o_text]
                    item["completed"] = True
                    item["completed_date"] = body.date
                    modified = True
                elif o_text in template_by_text:
                    tpl_item = template_by_text[o_text]
                    new_item = {
                        **tpl_item,
                        "id": str(uuid.uuid4()),
                        "completed": True,
                        "completed_date": body.date
                    }
                    existing_outcomes.append(new_item)
                    existing_by_text[o_text] = new_item
                    modified = True
                else:
                    new_item = {
                        "id": f"custom-{uuid.uuid4()}",
                        "level": batch.get("level", "Batch Topics"),
                        "module": "Class Topics",
                        "text": o_text,
                        "completed": True,
                        "completed_date": body.date
                    }
                    existing_outcomes.append(new_item)
                    existing_by_text[o_text] = new_item
                    modified = True
                    
            # Add and complete custom topics
            for c_text in custom_topics_to_add:
                c_text = c_text.strip()
                if not c_text:
                    continue
                if c_text in existing_by_text:
                    existing_by_text[c_text]["completed"] = True
                    existing_by_text[c_text]["completed_date"] = body.date
                    modified = True
                else:
                    new_item = {
                        "id": f"custom-{uuid.uuid4()}",
                        "level": batch.get("level", "Batch Topics"),
                        "module": "Class Topics",
                        "text": c_text,
                        "completed": True,
                        "completed_date": body.date
                    }
                    existing_outcomes.append(new_item)
                    existing_by_text[c_text] = new_item
                    modified = True
                    
            if modified:
                await db.student_progress.update_one(
                    {"student_id": sid},
                    {"$set": {"outcomes": existing_outcomes, "updated_at": now_ts}}
                )
                await db.students.update_one(
                    {"_id": sid},
                    {"$set": {"progress_updated_at": now_ts}}
                )
                
    return {"ok": True, "count": saved, "date": body.date, "topic": combined_topic}

@api.get("/schedule/today")
async def schedule_today(user: dict = Depends(require_roles("admin", "staff"))):
    """Return batches that have a session today, with student count."""
    key = today_day_key()
    batches = await db.batches.find().to_list(200)
    out = []
    for b in batches:
        for slot in b.get("schedule", []):
            if slot.get("day") == key:
                out.append({
                    "id": b["_id"], "name": b["name"], "level": b.get("level", ""),
                    "time": slot.get("time", ""), "duration_min": slot.get("duration_min", 60),
                    "student_count": len(b.get("student_ids", [])),
                    "coach": b.get("coach", ""),
                })
    out.sort(key=lambda x: x["time"])
    return out


async def seed_institutes():
    if await db.institutes.count_documents({}) > 0:
        return
    students = await db.students.find().to_list(100)
    
    inst1_id = str(uuid.uuid4())
    inst2_id = str(uuid.uuid4())
    
    inst1 = {
        "_id": inst1_id,
        "name": "Delhi Public School (DPS)",
        "type": "School",
        "contact_person": "Mrs. Sunita Kapoor (Activity Coordinator)",
        "phone": "+91-98765-43210",
        "email": "sports@dps-school.org",
        "address": "DPS Campus, Sector 4",
        "notes": "After-school chess club batches running every Tuesday and Thursday.",
        "status": "active",
        "created_at": iso(now_utc()),
        "updated_at": iso(now_utc())
    }
    inst2 = {
        "_id": inst2_id,
        "name": "Green Glen Residential Society",
        "type": "Society",
        "contact_person": "Rajesh Mehta (Secretary)",
        "phone": "+91-98111-22334",
        "email": "rwa@greenglen.org",
        "address": "Green Glen Layout Clubhouse",
        "notes": "Clubhouse weekend batches for society kids.",
        "status": "active",
        "created_at": iso(now_utc()),
        "updated_at": iso(now_utc())
    }
    await db.institutes.insert_many([inst1, inst2])
    
    if len(students) >= 2:
        await db.students.update_many(
            {"_id": {"$in": [s["_id"] for s in students[:2]]}},
            {"$set": {"institute_id": inst1_id, "institute_name": inst1["name"]}}
        )
    if len(students) >= 4:
        await db.students.update_many(
            {"_id": {"$in": [s["_id"] for s in students[2:4]]}},
            {"$set": {"institute_id": inst2_id, "institute_name": inst2["name"]}}
        )


@api.get("/institutes")
async def list_institutes(compact: bool = False, user: dict = Depends(require_roles("admin", "staff", "institute"))):
    proj = {"_id": 1, "name": 1, "type": 1} if compact else None
    if user["role"] == "institute" and user.get("linked_institute_id"):
        institutes = await db.institutes.find({"_id": user["linked_institute_id"]}, proj).to_list(1)
    else:
        institutes = await db.institutes.find({}, proj).sort("name", 1).to_list(500)
    counts = await db.students.aggregate([
        {"$match": {"institute_id": {"$exists": True, "$ne": None, "$ne": ""}}},
        {"$group": {"_id": "$institute_id", "count": {"$sum": 1}}}
    ]).to_list(500)
    count_map = {c["_id"]: c["count"] for c in counts}
    
    default_pay = None if compact else await get_default_payment_details()
    res = []
    for inst in institutes:
        doc = clean(inst)
        doc["student_count"] = count_map.get(doc["id"], 0)
        if not compact:
            doc["effective_payment_details"] = resolve_institute_payment_details(doc, default_pay)
        res.append(doc)
    return res

@api.post("/institutes")
async def create_institute(body: InstituteIn, user: dict = Depends(require_roles("admin", "staff"))):
    doc = {
        "_id": str(uuid.uuid4()),
        **body.model_dump(),
        "created_at": iso(now_utc()),
        "updated_at": iso(now_utc())
    }
    await db.institutes.insert_one(doc)
    out = clean(doc)
    out["student_count"] = 0
    default_pay = await get_default_payment_details()
    out["effective_payment_details"] = resolve_institute_payment_details(out, default_pay)
    return out

@api.get("/institutes/{iid}")
async def get_institute(iid: str, user: dict = Depends(require_roles("admin", "staff", "institute"))):
    if user["role"] == "institute" and user.get("linked_institute_id") and user.get("linked_institute_id") != iid:
        raise HTTPException(403, "Access denied to this institution")
    doc = await db.institutes.find_one({"_id": iid})
    if not doc:
        raise HTTPException(404, "Institute not found")
    student_count = await db.students.count_documents({"institute_id": iid})
    res = clean(doc)
    res["student_count"] = student_count
    default_pay = await get_default_payment_details()
    res["default_payment_details"] = default_pay
    res["effective_payment_details"] = resolve_institute_payment_details(res, default_pay)
    return res

@api.patch("/institutes/{iid}")
async def update_institute(iid: str, body: InstituteUpdate, user: dict = Depends(require_roles("admin", "staff"))):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if ("has_custom_payment_details" in updates or "payment_details" in updates) and user["role"] != "admin":
        raise HTTPException(403, "Only admins can modify payment details")
    if updates:
        updates["updated_at"] = iso(now_utc())
        await db.institutes.update_one({"_id": iid}, {"$set": updates})
        if "name" in updates:
            await db.students.update_many(
                {"institute_id": iid},
                {"$set": {"institute_name": updates["name"]}}
            )
    doc = await db.institutes.find_one({"_id": iid})
    if not doc:
        raise HTTPException(404, "Institute not found")
    student_count = await db.students.count_documents({"institute_id": iid})
    res = clean(doc)
    res["student_count"] = student_count
    default_pay = await get_default_payment_details()
    res["default_payment_details"] = default_pay
    res["effective_payment_details"] = resolve_institute_payment_details(res, default_pay)
    return res

@api.delete("/institutes/{iid}")
async def delete_institute(iid: str, user: dict = Depends(require_roles("admin"))):
    await db.students.update_many(
        {"institute_id": iid},
        {"$set": {"institute_id": None, "institute_name": None}}
    )
    await db.institutes.delete_one({"_id": iid})
    return {"ok": True}

@api.get("/institutes/{iid}/students")
async def get_institute_students(iid: str, user: dict = Depends(require_roles("admin", "staff", "institute"))):
    if user["role"] == "institute" and user.get("linked_institute_id") and user.get("linked_institute_id") != iid:
        raise HTTPException(403, "Access denied to this institution")
    inst = await db.institutes.find_one({"_id": iid})
    if not inst:
        raise HTTPException(404, "Institute not found")
    students = await db.students.find({"institute_id": iid}).to_list(1000)
    inst_map = {iid: inst}
    default_pay = await get_default_payment_details()
    now_dt = now_utc()
    cur_payments = await db.payments.find({"year": now_dt.year, "month": now_dt.month}).to_list(2000)
    cur_pay_map = {str(p["student_id"]): p for p in cur_payments}

    enriched = [await _enrich_student(s, user["role"], inst_map, default_pay, cur_pay_map) for s in students]
    # Arrange students whose progress was updated recently on the top
    enriched.sort(key=lambda s: (s.get("name") or "").lower())
    enriched.sort(key=lambda s: s.get("progress_updated_at") or "", reverse=True)
    return enriched

@api.get("/settings/payment-details")
async def get_payment_details_endpoint(user: dict = Depends(get_current_user)):
    return await get_default_payment_details()

@api.put("/settings/payment-details")
async def update_payment_details_endpoint(body: PaymentDetailsUpdate, user: dict = Depends(require_roles("admin"))):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    updates["updated_at"] = iso(now_utc())
    await db.settings.update_one(
        {"_id": "default_payment_details"},
        {"$set": updates},
        upsert=True
    )
    return await get_default_payment_details()

@api.post("/institutes/{iid}/students")
async def assign_students_to_institute(iid: str, body: AssignStudentsIn, user: dict = Depends(require_roles("admin", "staff"))):
    inst = await db.institutes.find_one({"_id": iid})
    if not inst:
        raise HTTPException(404, "Institute not found")
    if body.student_ids:
        await db.students.update_many(
            {"_id": {"$in": body.student_ids}},
            {"$set": {"institute_id": iid, "institute_name": inst["name"]}}
        )
    return {"ok": True, "assigned_count": len(body.student_ids)}

@api.delete("/institutes/{iid}/students/{sid}")
async def unassign_student_from_institute(iid: str, sid: str, user: dict = Depends(require_roles("admin", "staff"))):
    await db.students.update_one(
        {"_id": sid, "institute_id": iid},
        {"$set": {"institute_id": None, "institute_name": None}}
    )
    return {"ok": True}


async def get_crm_context():
    students = await db.students.find().to_list(1000)
    leads = await db.leads.find().to_list(1000)
    tasks = await db.tasks.find().to_list(1000)
    batches = await db.batches.find().to_list(1000)
    users = await db.users.find().to_list(1000)
    today = date.today()
    payments = await db.payments.find({"year": today.year, "month": today.month}).to_list(1000)

    s_lines = []
    for s in students:
        s_lines.append(f"- {s['name']} | Level: {s.get('level','')} | Phone: {s.get('phone','')} | Parent: {s.get('parent_name','')} ({s.get('parent_phone','')}) | Fee: Rs.{s.get('monthly_fee',0)} | Status: {s.get('status','')}")

    l_lines = []
    for l in leads:
        last_call = l.get("call_logs", [])
        last_call_note = last_call[0]["remarks"] if last_call else "no calls yet"
        l_lines.append(f"- {l['name']} | Stage: {l.get('stage','')} | Phone: {l.get('phone','')} | Source: {l.get('source','')} | Last call remarks: {last_call_note} | Follow-up: {l.get('next_follow_up','none')}")

    p_lines = []
    students_map = {s["_id"]: s for s in students}
    for p in payments:
        s = students_map.get(p["student_id"])
        name = s["name"] if s else "?"
        p_lines.append(f"- {name} | {p['month']}/{p['year']} | Rs.{p['amount']} | {p['status']}")

    users_map = {u["_id"]: u["name"] for u in users}
    batches_map = {b["_id"]: b["name"] for b in batches}
    
    t_lines = []
    for t in tasks:
        assignee = t.get("assignee")
        if assignee == "all_staff":
            assignee_name = "All Staff"
        elif assignee == "all_students":
            assignee_name = "All Students"
        else:
            assignee_name = users_map.get(assignee, batches_map.get(assignee, "Unknown"))
        t_lines.append(f"- [{t.get('status','pending')}] {t.get('title','')} | Assigned to: {assignee_name} | Due: {t.get('due_date','')}")
        
    b_lines = []
    for b in batches:
        b_student_names = [students_map.get(sid, {}).get("name", "?") for sid in b.get("student_ids", [])]
        schedules = [f"{s.get('day')} {s.get('time')} ({s.get('duration_min')}m)" for s in b.get("schedule", [])]
        schedule_str = ", ".join(schedules) if schedules else "No schedule"
        b_lines.append(f"- {b['name']} | Level: {b.get('level','')} | Coach: {b.get('coach','')} | Schedule: {schedule_str} | Students: {', '.join(b_student_names)}")

    return (
        f"CURRENT DATE: {today.isoformat()}\n\n"
        f"=== STUDENTS ({len(students)}) ===\n" + "\n".join(s_lines) + "\n\n"
        f"=== LEADS ({len(leads)}) ===\n" + "\n".join(l_lines) + "\n\n"
        f"=== THIS MONTH PAYMENTS ({len(payments)}) ===\n" + "\n".join(p_lines) + "\n\n"
        f"=== TASKS ({len(tasks)}) ===\n" + "\n".join(t_lines) + "\n\n"
        f"=== BATCHES ({len(batches)}) ===\n" + "\n".join(b_lines)
    )

@api.get("/users")
async def get_users(user: dict = Depends(require_roles("admin"))):
    users = await db.users.find({}, {"password_hash": 0}).to_list(1000)
    return [clean(u) for u in users]

@api.post("/users")
async def create_user(body: UserIn, user: dict = Depends(require_roles("admin"))):
    existing = await db.users.find_one({"email": body.email})
    if existing:
        raise HTTPException(400, "Email already exists")
    pwd_hash = bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode()
    linked_student_id = body.linked_student_id if body.linked_student_id else None
    linked_institute_id = body.linked_institute_id if body.linked_institute_id else None
    doc = {
        "_id": str(uuid.uuid4()),
        "name": body.name,
        "email": body.email,
        "password_hash": pwd_hash,
        "role": body.role,
        "linked_student_id": linked_student_id,
        "linked_institute_id": linked_institute_id,
        "created_at": iso(now_utc())
    }
    await db.users.insert_one(doc)

    if body.role == "student" and linked_student_id:
        st = await db.students.find_one({"_id": linked_student_id})
        if st and not st.get("email"):
            await db.students.update_one({"_id": linked_student_id}, {"$set": {"email": body.email}})

    doc.pop("password_hash", None)
    return clean(doc)

@api.patch("/users/{uid}")
async def update_user(uid: str, body: UserUpdate, user: dict = Depends(require_roles("admin"))):
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(400, "No fields to update")
    if "role" in updates and uid == user["_id"] and updates["role"] != user["role"]:
        raise HTTPException(400, "Cannot change your own role")
    if "password" in updates:
        updates["password_hash"] = bcrypt.hashpw(updates.pop("password").encode(), bcrypt.gensalt()).decode()
    if "linked_student_id" in updates and not updates["linked_student_id"]:
        updates["linked_student_id"] = None
    if "linked_institute_id" in updates and not updates["linked_institute_id"]:
        updates["linked_institute_id"] = None
    await db.users.update_one({"_id": uid}, {"$set": updates})
    doc = await db.users.find_one({"_id": uid}, {"password_hash": 0})
    return clean(doc)

@api.delete("/users/{uid}")
async def delete_user(uid: str, user: dict = Depends(require_roles("admin"))):
    if uid == user["_id"]:
        raise HTTPException(400, "Cannot delete yourself")
    await db.users.delete_one({"_id": uid})
    return {"status": "ok"}

@api.get("/tasks")
async def get_tasks(user: dict = Depends(get_current_user)):
    if user["role"] == "institute":
        iid = user.get("linked_institute_id")
        if not iid:
            return []
        inst_students = await db.students.find({"institute_id": iid}, {"_id": 1, "batch_id": 1}).to_list(1000)
        student_ids = [s["_id"] for s in inst_students]
        student_batch_ids = [s["batch_id"] for s in inst_students if s.get("batch_id")]

        batch_query = {"$or": [{"institute_id": iid}]}
        if student_ids:
            batch_query["$or"].append({"student_ids": {"$in": student_ids}})
        inst_batches = await db.batches.find(batch_query, {"_id": 1}).to_list(500)
        batch_ids = [b["_id"] for b in inst_batches]

        student_user_ids = []
        if student_ids:
            stu_users = await db.users.find(
                {"role": "student", "linked_student_id": {"$in": student_ids}},
                {"_id": 1}
            ).to_list(1000)
            student_user_ids = [u["_id"] for u in stu_users]

        assignee_ids = list(set(student_ids + batch_ids + student_batch_ids + student_user_ids))
        if student_ids:
            assignee_ids.append("all_students")

        if not assignee_ids:
            return []
        tasks = await db.tasks.find({"assignee": {"$in": assignee_ids}}).sort("created_at", -1).to_list(1000)
    elif user["role"] == "admin":
        tasks = await db.tasks.find().sort("created_at", -1).to_list(1000)
    elif user["role"] == "staff":
        # Staff see all student/batch homework assigned by any coach/admin, plus tasks they created or assigned to them/all_staff
        staff_admin_users = await db.users.find({"role": {"$in": ["admin", "staff"]}}, {"_id": 1}).to_list(500)
        other_staff_ids = [u["_id"] for u in staff_admin_users if u["_id"] != user["_id"]]
        if other_staff_ids:
            tasks = await db.tasks.find({
                "$or": [
                    {"created_by": user["_id"]},
                    {"assignee": {"$nin": other_staff_ids}}
                ]
            }).sort("created_at", -1).to_list(1000)
        else:
            tasks = await db.tasks.find().sort("created_at", -1).to_list(1000)
    else:  # student
        queries = [{"assignee": user["_id"]}, {"assignee": "all_students"}]
        if user.get("linked_student_id"):
            queries.append({"assignee": user["linked_student_id"]})
            s = await db.students.find_one({"_id": user["linked_student_id"]})
            if s and s.get("batch_id"):
                queries.append({"assignee": s["batch_id"]})
        tasks = await db.tasks.find({"$or": queries}).sort("created_at", -1).to_list(1000)

    # Enrich tasks with creator details (created_by_name, created_by_role)
    creator_ids = list(set([t.get("created_by") for t in tasks if t.get("created_by")]))
    if creator_ids:
        creators = await db.users.find({"_id": {"$in": creator_ids}}, {"name": 1, "role": 1, "email": 1}).to_list(None)
        creator_map = {str(c["_id"]): c for c in creators}
        for t in tasks:
            cid = str(t.get("created_by") or "")
            c_info = creator_map.get(cid)
            if c_info:
                t["created_by_name"] = c_info.get("name") or c_info.get("email")
                t["created_by_role"] = c_info.get("role")
            else:
                t["created_by_name"] = "Admin"
                t["created_by_role"] = "admin"
    else:
        for t in tasks:
            t["created_by_name"] = "Admin"
            t["created_by_role"] = "admin"

    return [clean(t) for t in tasks]

@api.post("/tasks")
async def create_task(body: TaskIn, user: dict = Depends(require_roles("admin", "staff"))):
    if user["role"] == "staff":
        if body.assignee == "all_staff":
            raise HTTPException(403, "Staff members can only assign tasks to students")
        target_user = await db.users.find_one({"_id": body.assignee})
        if target_user and target_user.get("role") in ("admin", "staff"):
            raise HTTPException(403, "Staff members can only assign tasks to students")

    doc = {
        "_id": str(uuid.uuid4()),
        "title": body.title,
        "description": body.description,
        "assignee": body.assignee,
        "due_date": body.due_date,
        "pdf_url": body.pdf_url,
        "pdf_name": body.pdf_name,
        "pdf_file_id": body.pdf_file_id,
        "pdf_type": body.pdf_type,
        "pdf_size": body.pdf_size,
        "status": "pending",
        "created_by": user["_id"],
        "created_at": iso(now_utc())
    }
    await db.tasks.insert_one(doc)
    doc["created_by_name"] = user.get("name") or user.get("email")
    doc["created_by_role"] = user.get("role")
    return clean(doc)

@api.post("/tasks/upload-pdf")
async def upload_task_pdf(body: TaskPdfUploadIn, user: dict = Depends(require_roles("admin", "staff", "student"))):
    if not body.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported")
    
    raw_data = body.data
    if "," in raw_data:
        raw_data = raw_data.split(",", 1)[1]
    
    try:
        decoded = base64.b64decode(raw_data)
    except Exception:
        raise HTTPException(400, "Invalid base64 payload")
    
    # 15MB file limit
    if len(decoded) > 15 * 1024 * 1024:
        raise HTTPException(400, "File size exceeds 15MB limit")
    
    file_id = str(uuid.uuid4())
    file_doc = {
        "_id": file_id,
        "filename": body.filename,
        "content_type": "application/pdf",
        "data": raw_data,
        "size": len(decoded),
        "uploaded_by": user["_id"],
        "created_at": iso(now_utc())
    }
    await db.task_files.insert_one(file_doc)
    return {
        "file_id": file_id,
        "filename": file_doc["filename"],
        "url": f"/api/tasks/file/{file_id}",
        "size": file_doc["size"]
    }

@api.get("/tasks/file/{file_id}")
async def get_task_file(file_id: str, download: Optional[bool] = False):
    doc = await db.task_files.find_one({"_id": file_id})
    if not doc:
        raise HTTPException(404, "PDF file not found")
    
    file_bytes = base64.b64decode(doc["data"])
    filename = doc.get("filename", "assignment.pdf")
    disposition = "attachment" if download else "inline"
    safe_filename = urllib.parse.quote(filename)
    
    return Response(
        content=file_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"; filename*=UTF-8\'\'{safe_filename}',
            "Cache-Control": "public, max-age=86400",
            "Content-Type": "application/pdf"
        }
    )

@api.post("/tasks/{tid}/submit")
async def submit_task_solution(tid: str, body: TaskSolutionIn, user: dict = Depends(get_current_user)):
    task = await db.tasks.find_one({"_id": tid})
    if not task:
        raise HTTPException(404, "Task not found")

    student_name = user.get("name") or user.get("email")
    if user.get("linked_student_id"):
        st = await db.students.find_one({"_id": user["linked_student_id"]})
        if st:
            student_name = st.get("name") or student_name

    solution_doc = {
        "solution_text": body.solution_text or "",
        "solution_url": body.solution_url,
        "solution_name": body.solution_name,
        "solution_file_id": body.solution_file_id,
        "submitted_at": iso(now_utc()),
        "submitted_by_id": user["_id"],
        "submitted_by_name": student_name
    }

    await db.tasks.update_one(
        {"_id": tid},
        {"$set": {
            "solution": solution_doc,
            "status": "submitted",
            "updated_at": iso(now_utc())
        }}
    )
    doc = await db.tasks.find_one({"_id": tid})
    return clean(doc)

@api.delete("/tasks/{tid}")
async def delete_task(tid: str, user: dict = Depends(require_roles("admin", "staff"))):
    task = await db.tasks.find_one({"_id": tid})
    if not task:
        raise HTTPException(404, "Task not found")
    if user["role"] == "staff" and task.get("created_by") != user["_id"]:
        raise HTTPException(403, "Staff can only delete tasks created by them")
    if task.get("pdf_file_id"):
        other_refs = await db.tasks.count_documents({"_id": {"$ne": tid}, "pdf_file_id": task["pdf_file_id"]})
        if other_refs == 0:
            await db.task_files.delete_one({"_id": task["pdf_file_id"]})
    if task.get("solution", {}).get("solution_file_id"):
        await db.task_files.delete_one({"_id": task["solution"]["solution_file_id"]})
    await db.tasks.delete_one({"_id": tid})
    return {"ok": True}

@api.patch("/tasks/{tid}")
async def update_task_status(tid: str, body: TaskUpdate, user: dict = Depends(get_current_user)):
    task = await db.tasks.find_one({"_id": tid})
    if not task:
        raise HTTPException(404, "Task not found")

    if user["role"] in ("student", "institute"):
        raise HTTPException(403, "Only the admin or assigning coach can mark tasks as completed.")

    # Only admin or the staff member who assigned the task to student can mark it as completed
    if user["role"] == "staff":
        if task.get("created_by") != user["_id"] and task.get("assignee") != user["_id"]:
            raise HTTPException(403, "Only the admin or the coach who assigned this task can update its status.")

    await db.tasks.update_one({"_id": tid}, {"$set": {"status": body.status, "updated_at": iso(now_utc())}})
    doc = await db.tasks.find_one({"_id": tid})
    return clean(doc)

@api.post("/chat")
async def chat(body: ChatIn, user: dict = Depends(require_roles("admin", "staff"))):
    session_id = body.session_id or str(uuid.uuid4())
    
    await db.chat_messages.insert_one({
        "_id": str(uuid.uuid4()), "session_id": session_id, "user_id": user["_id"],
        "role": "user", "content": body.message, "created_at": iso(now_utc())
    })
    
    if not genai_client:
        reply = "AI Chat requires a Gemini API key. Please set GEMINI_API_KEY in the environment."
    else:
        try:
            from google import genai
            crm_context = await get_crm_context()
            system_instruction = "You are a helpful CRM assistant for The Chess Lifestyle academy. Use ONLY the following data to answer questions:\n\n" + crm_context
            
            history_docs = await db.chat_messages.find({"session_id": session_id}).sort("created_at", 1).to_list(20)
            
            contents = []
            for doc in history_docs[:-1]:
                role = "user" if doc["role"] == "user" else "model"
                contents.append({"role": role, "parts": [{"text": doc["content"]}]})
            contents.append({"role": "user", "parts": [{"text": body.message}]})
            
            response = genai_client.models.generate_content(
                model="gemini-2.5-flash",
                contents=contents,
                config={"system_instruction": system_instruction, "temperature": 0.2}
            )
            reply = response.text
        except Exception as e:
            logger.error(f"Gemini error: {e}")
            reply = f"Error calling AI: {str(e)}"

    await db.chat_messages.insert_one({
        "_id": str(uuid.uuid4()), "session_id": session_id, "user_id": user["_id"],
        "role": "assistant", "content": reply, "created_at": iso(now_utc())
    })

    return {"reply": reply, "session_id": session_id}

@api.get("/transactions")
async def list_transactions(user: dict = Depends(require_roles("admin", "staff"))):
    docs = await db.transactions.find().sort("date", -1).to_list(1000)
    return [clean(d) for d in docs]

@api.post("/transactions")
async def create_transaction(body: TransactionIn, user: dict = Depends(require_roles("admin", "staff"))):
    doc = {
        "_id": str(uuid.uuid4()),
        **body.model_dump(),
        "created_at": iso(now_utc())
    }
    await db.transactions.insert_one(doc)
    return clean(doc)

@api.delete("/transactions/{tid}")
async def delete_transaction(tid: str, user: dict = Depends(require_roles("admin"))):
    await db.transactions.delete_one({"_id": tid})
    return {"ok": True}

@api.get("/tally/summary")
async def tally_summary(year: Optional[int] = None, user: dict = Depends(require_roles("admin", "staff"))):
    y = year or date.today().year
    payments = await db.payments.find({"status": "paid", "year": y}).to_list(None)
    payment_revenue = sum(p.get("amount", 0) for p in payments)
    
    # We load all transactions for the year for P&L, but we load ALL transactions for founder balances
    tx_docs_all = await db.transactions.find().to_list(None)
    tx_docs_year = [t for t in tx_docs_all if t.get("date", "").startswith(f"{y}-")]
    
    manual_income = sum(t.get("amount", 0) for t in tx_docs_year if t.get("type") == "income")
    total_expense = sum(t.get("amount", 0) for t in tx_docs_year if t.get("type") == "expense")
    
    total_income = payment_revenue + manual_income
    net_profit = total_income - total_expense

    # Category breakdown for expenses in selected year
    category_breakdown = {}
    for t in tx_docs_year:
        if t.get("type") == "expense":
            cat = t.get("category", "Other")
            category_breakdown[cat] = category_breakdown.get(cat, 0) + t.get("amount", 0)
    
    # Calculate founder balances from ALL transactions
    founder_balances = {}
    for t in tx_docs_all:
        inv = t.get("investor")
        if inv:
            if inv not in founder_balances:
                founder_balances[inv] = {"invested": 0, "repaid": 0, "pending": 0}
            if t.get("category") == "Investment":
                founder_balances[inv]["invested"] += t.get("amount", 0)
            elif t.get("category") == "Repayment":
                founder_balances[inv]["repaid"] += t.get("amount", 0)
                
    for f in founder_balances:
        founder_balances[f]["pending"] = founder_balances[f]["invested"] - founder_balances[f]["repaid"]

    # Distinct years available from payments and transactions
    years_set = {date.today().year, y}
    distinct_pm_years = await db.payments.distinct("year")
    if distinct_pm_years:
        years_set.update([int(yr) for yr in distinct_pm_years if yr])
    for t in tx_docs_all:
        d_str = t.get("date", "")
        if len(d_str) >= 4 and d_str[:4].isdigit():
            years_set.add(int(d_str[:4]))
    available_years = sorted(list(years_set), reverse=True)
    
    monthly_data = []
    for month in range(1, 13):
        m_payments = sum(p.get("amount", 0) for p in payments if p.get("month") == month)
        m_str = f"{y}-{month:02d}"
        m_tx = [t for t in tx_docs_year if t.get("date", "").startswith(m_str)]
        m_inc = sum(t.get("amount", 0) for t in m_tx if t.get("type") == "income")
        m_exp = sum(t.get("amount", 0) for t in m_tx if t.get("type") == "expense")
        monthly_data.append({
            "month": month,
            "income": m_payments + m_inc,
            "fees_income": m_payments,
            "manual_income": m_inc,
            "expense": m_exp,
            "profit": (m_payments + m_inc) - m_exp
        })
        
    return {
        "year": y,
        "available_years": available_years,
        "total_income": total_income,
        "payment_revenue": payment_revenue,
        "manual_income": manual_income,
        "total_expense": total_expense,
        "net_profit": net_profit,
        "category_breakdown": category_breakdown,
        "monthly_data": monthly_data,
        "founder_balances": founder_balances
    }

@api.get("/notifications/vapid-public-key")
async def get_vapid_public_key():
    return {"vapid_public_key": VAPID_PUBLIC_KEY}

@api.post("/notifications/subscribe")
async def subscribe_push(body: PushSubscriptionIn, user: dict = Depends(get_current_user)):
    sub_doc = {
        "_id": str(uuid.uuid4()),
        "user_id": user["_id"],
        "subscription": body.subscription,
        "created_at": iso(now_utc())
    }
    await db.push_subscriptions.delete_many({"subscription.endpoint": body.subscription.get("endpoint")})
    await db.push_subscriptions.insert_one(sub_doc)
    return {"ok": True}

@api.post("/notifications/{nid}/read")
async def mark_notification_read(nid: str, user: dict = Depends(get_current_user)):
    await db.notifications.update_one({"_id": nid, "user_id": user["_id"]}, {"$set": {"read": True}})
    return {"ok": True}

@api.post("/notifications/push")
async def send_custom_push(body: CustomPushIn, user: dict = Depends(require_roles("admin"))):
    target = body.target
    query = {}
    if target == "all":
        pass 
    elif target.startswith("role:"):
        role = target.split(":")[1]
        users = await db.users.find({"role": role}).to_list(None)
        uids = [u["_id"] for u in users]
        query = {"user_id": {"$in": uids}}
    else:
        query = {"user_id": target}
    
    subs = await db.push_subscriptions.find(query).to_list(None)
    sent = 0
    for sub in subs:
        try:
            webpush(
                subscription_info=sub["subscription"],
                data=body.message,
                vapid_private_key=VAPID_PRIVATE_KEY,
                vapid_claims=VAPID_CLAIMS
            )
            sent += 1
        except WebPushException as e:
            if e.response and e.response.status_code in [404, 410]:
                await db.push_subscriptions.delete_one({"_id": sub["_id"]})
    return {"ok": True, "sent": sent}

@api.post("/notifications/trigger-pending")
async def trigger_pending(user: dict = Depends(require_roles("admin"))):
    await notify_pending_tasks()
    return {"ok": True}


@app.get("/health")
@app.get("/")
def health_check():
    return {"status": "ok"}

app.include_router(api)

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_URL, "https://chesslifestylecrm.vercel.app", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("shutdown")
async def shutdown():
    client.close()
