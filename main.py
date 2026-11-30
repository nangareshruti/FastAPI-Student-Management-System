import psycopg2
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler
import redis
from dotenv import load_dotenv
import os
import asyncio
import time
from datetime import datetime, timedelta


from fastapi import FastAPI, HTTPException, Depends, Query, UploadFile, File, Request, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from passlib.context import CryptContext
from jose import jwt, JWTError
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError, PyMongoError

load_dotenv()

# ---------------- APP ----------------
app = FastAPI(
    title="FastAPI Student Management System",
    description="Student Management API with CRUD, authentication, uploads, pagination, and MongoDB.",
    version="1.0.0",
)
# ---------------- RATE LIMITING ----------------

limiter = Limiter(key_func=get_remote_address)

app.state.limiter = limiter

app.add_exception_handler(
    RateLimitExceeded,
    _rate_limit_exceeded_handler
)

# ---------------- TASK 70: CORS ----------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------- CONFIGURATION ----------------
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
SECRET_KEY = os.getenv("SECRET_KEY", "learning_secret_key_change_this")
ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 30))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", 7))
oauth2_scheme = HTTPBearer()

# ---------------- TASK 73: MONGODB CONNECTION ----------------
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
database = client["fastapi_student_db"]
students_collection = database["students"]
users_collection = database["users"]

# Create unique indexes
students_collection.create_index("id", unique=True)
users_collection.create_index("email", unique=True)

UPLOAD_FOLDER = "uploads"
IMAGE_FOLDER = "images"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(IMAGE_FOLDER, exist_ok=True)

# ---------------- REDIS CONNECTION ----------------

redis_client = redis.Redis(
    host="localhost",
    port=6379,
    decode_responses=True
)

# Test Redis connection
redis_client.ping()
# ---------------- POSTGRESQL CONNECTION ----------------

POSTGRES_HOST = "localhost"
POSTGRES_PORT = "5432"
POSTGRES_DB = "fastapi_students"
POSTGRES_USER = "postgres"
POSTGRES_PASSWORD = "1234"


def get_postgres_connection():
    return psycopg2.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        database=POSTGRES_DB,
        user=POSTGRES_USER,
        password=POSTGRES_PASSWORD
    )

# ---------------- MODELS ----------------
class Student(BaseModel):
    id: int
    name: str = Field(min_length=2)
    age: int = Field(ge=15, le=100)
    course: str

class RegisterUser(BaseModel):
    username: str
    email: str
    password: str = Field(min_length=6)
    role: str = "user"

class LoginUser(BaseModel):
    email: str
    password: str

class RefreshRequest(BaseModel):
    refresh_token: str

# ---------------- TOKEN CREATION ----------------
def create_access_token(data: dict):
    payload = data.copy()
    payload.update({"exp": datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES), "type": "access"})
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def create_refresh_token(data: dict):
    payload = data.copy()
    payload.update({"exp": datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS), "type": "refresh"})
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

# ---------------- TOKEN VERIFICATION ----------------
def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(oauth2_scheme)):
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("sub")
        token_type = payload.get("type")
        if email is None or token_type != "access":
            raise HTTPException(status_code=401, detail="Invalid access token")
        return email
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

# ---------------- ROLE AUTHORIZATION ----------------
def role_required(required_role: str):
    def check_role(current_user: str = Depends(get_current_user)):
        user = users_collection.find_one({"email": current_user})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if user.get("role") != required_role:
            raise HTTPException(status_code=403, detail="Access denied")
        return current_user
    return check_role

# ---------------- HOME ----------------
@app.get("/")
def home():
    return {"message": "Welcome to Student Management API!"}

# ---------------- MONGODB STATUS ----------------
@app.get("/mongodb-status")
def mongodb_status():
    try:
        client.admin.command("ping")
        return {"message": "MongoDB connected successfully", "database": database.name}
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail=f"MongoDB connection failed: {str(exc)}")

# ---------------- CREATE STUDENT ----------------
@app.post("/students")
def add_student(student: Student):
    try:
        students_collection.insert_one(student.model_dump())
    except DuplicateKeyError:
        raise HTTPException(status_code=400, detail="Student ID already exists")
    except PyMongoError as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {str(exc)}")
    return {"message": "Student added successfully", "student": student.model_dump()}

# ---------------- GET STUDENTS: PAGINATION, FILTERING, SORTING ----------------
@app.get("/students")
def get_students(
    page: int = Query(1, ge=1),
    limit: int = Query(5, ge=1, le=100),
    course: str = None,
    min_age: int = Query(None, ge=15),
    max_age: int = Query(None, le=100),
    sort_by: str = Query("id"),
    order: str = Query("asc")
):
    allowed_sort_fields = ["id", "name", "age", "course"]
    if sort_by not in allowed_sort_fields:
        raise HTTPException(status_code=400, detail="Invalid sort field")
    if order.lower() not in ["asc", "desc"]:
        raise HTTPException(status_code=400, detail="Order must be asc or desc")

    filters = {}
    if course:
        filters["course"] = {"$regex": f"^{course}$", "$options": "i"}
    age_filter = {}
    if min_age is not None:
        age_filter["$gte"] = min_age
    if max_age is not None:
        age_filter["$lte"] = max_age
    if age_filter:
        filters["age"] = age_filter

    total_students = students_collection.count_documents(filters)
    sort_direction = 1 if order.lower() == "asc" else -1
    start = (page - 1) * limit
    results = list(students_collection.find(filters, {"_id": 0}).sort(sort_by, sort_direction).skip(start).limit(limit))
    return {
        "page": page,
        "limit": limit,
        "total_students": total_students,
        "total_pages": (total_students + limit - 1) // limit,
        "students": results
    }

# ---------------- GET STUDENT BY ID ----------------
@app.get("/students/{student_id}")
def get_student(student_id: int):
    student = students_collection.find_one({"id": student_id}, {"_id": 0})
    if student:
        return student
    raise HTTPException(status_code=404, detail="Student not found")

# ---------------- UPDATE STUDENT ----------------
@app.put("/students/{student_id}")
def update_student(student_id: int, updated_data: Student):
    if updated_data.id != student_id:
        raise HTTPException(status_code=400, detail="Student ID cannot be changed")
    result = students_collection.update_one({"id": student_id}, {"$set": updated_data.model_dump()})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Student not found")
    return {"message": "Student updated successfully", "student": updated_data.model_dump()}

# ---------------- DELETE STUDENT ----------------
@app.delete("/students/{student_id}")
def delete_student(student_id: int):
    result = students_collection.delete_one({"id": student_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Student not found")
    return {"message": "Student deleted successfully"}

# ---------------- REGISTER USER ----------------
@app.post("/register")
def register_user(user: RegisterUser):
    if users_collection.find_one({"email": user.email}):
        raise HTTPException(status_code=400, detail="Email already registered")
    hashed_password = pwd_context.hash(user.password)
    user_document = {"username": user.username, "email": user.email, "password": hashed_password, "role": user.role}
    try:
        users_collection.insert_one(user_document)
    except DuplicateKeyError:
        raise HTTPException(status_code=400, detail="Email already registered")
    return {"message": "User registered successfully", "role": user.role}

# ---------------- LOGIN ----------------
@app.post("/login")
def login_user(user: LoginUser):
    existing_user = users_collection.find_one({"email": user.email})
    if not existing_user:
        raise HTTPException(status_code=404, detail="User not found")
    if not pwd_context.verify(user.password, existing_user["password"]):
        raise HTTPException(status_code=401, detail="Incorrect password")
    access_token = create_access_token({"sub": user.email})
    refresh_token = create_refresh_token({"sub": user.email})
    return {
        "message": "Login successful",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "role": existing_user["role"]
    }

# ---------------- REFRESH TOKEN ----------------
@app.post("/refresh")
def refresh_access_token(request: RefreshRequest):
    try:
        payload = jwt.decode(request.refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("sub")
        token_type = payload.get("type")
        if email is None or token_type != "refresh":
            raise HTTPException(status_code=401, detail="Invalid refresh token")
        new_access_token = create_access_token({"sub": email})
        return {"message": "Access token refreshed successfully", "access_token": new_access_token, "token_type": "bearer"}
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

# ---------------- PROFILE ----------------
@app.get("/profile")
def get_profile(current_user: str = Depends(get_current_user)):
    return {"message": "Access granted", "email": current_user}

# ---------------- ADMIN ----------------
@app.get("/admin")
def admin_dashboard(current_user: str = Depends(role_required("admin"))):
    return {"message": "Welcome Admin!", "email": current_user}

# ---------------- USER ----------------
@app.get("/user")
def user_dashboard(current_user: str = Depends(role_required("user"))):
    return {"message": "Welcome User!", "email": current_user}

# ---------------- FILE UPLOAD ----------------
@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    file_path = os.path.join(UPLOAD_FOLDER, file.filename)
    with open(file_path, "wb") as buffer:
        buffer.write(await file.read())
    return {"message": "File uploaded successfully", "filename": file.filename, "file_path": file_path}

# ---------------- IMAGE UPLOAD ----------------
@app.post("/upload-image")
async def upload_image(file: UploadFile = File(...)):
    allowed_extensions = [".jpg", ".jpeg", ".png", ".gif", ".webp"]
    file_extension = os.path.splitext(file.filename)[1].lower()
    if file_extension not in allowed_extensions:
        raise HTTPException(status_code=400, detail="Only image files are allowed")
    image_path = os.path.join(IMAGE_FOLDER, file.filename)
    with open(image_path, "wb") as buffer:
        buffer.write(await file.read())
    return {"message": "Image uploaded successfully", "filename": file.filename, "image_path": image_path}

# ---------------- TASK 66: SYNC AND ASYNC ----------------
@app.get("/sync")
def synchronous_api():
    time.sleep(5)
    return {"message": "Synchronous API completed", "type": "sync"}

@app.get("/async")
async def asynchronous_api():
    await asyncio.sleep(5)
    return {"message": "Asynchronous API completed", "type": "async"}

@app.get("/async-students")
async def get_students_async():
    await asyncio.sleep(1)
    all_students = list(students_collection.find({}, {"_id": 0}))
    return {"message": "Students fetched asynchronously", "students": all_students}

# ---------------- TASK 67: EXCEPTION HANDLING ----------------
@app.get("/exception-demo/{student_id}")
def exception_demo(student_id: int):
    if student_id <= 0:
        raise HTTPException(status_code=400, detail="Student ID must be greater than zero")
    student = students_collection.find_one({"id": student_id}, {"_id": 0})
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    return {"message": "Student found successfully", "student": student}

# ---------------- TASK 68: CUSTOM EXCEPTION ----------------
class StudentNotFoundException(Exception):
    def __init__(self, student_id: int):
        self.student_id = student_id

@app.exception_handler(StudentNotFoundException)
async def student_not_found_handler(request: Request, exc: StudentNotFoundException):
    return JSONResponse(status_code=404, content={
        "error": "Student Not Found",
        "student_id": exc.student_id,
        "message": f"Student with ID {exc.student_id} does not exist"
    })

@app.get("/custom-exception/{student_id}")
def custom_exception_demo(student_id: int):
    student = students_collection.find_one({"id": student_id}, {"_id": 0})
    if student is None:
        raise StudentNotFoundException(student_id)
    return {"message": "Student found", "student": student}

# ---------------- TASK 69: MIDDLEWARE ----------------
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.perf_counter()
    print(f"Request received: {request.method} {request.url.path}")
    response = await call_next(request)
    process_time = time.perf_counter() - start_time
    print(f"Request completed in {process_time:.4f} seconds")
    response.headers["X-Process-Time"] = str(process_time)
    return response

# ---------------- TASK 71: BACKGROUND TASKS ----------------
def send_notification(message: str):
    time.sleep(3)
    print(f"Background task completed: {message}")

@app.post("/background-task")
def create_background_task(message: str, background_tasks: BackgroundTasks):
    background_tasks.add_task(send_notification, message)
    return {"message": "Background task started successfully", "task_message": message}

# ---------------- REDIS CACHE DEMO ----------------

@app.post("/cache/{key}")
def set_cache(key: str, value: str):
    redis_client.setex(key, 60, value)

    return {
        "message": "Data cached successfully",
        "key": key,
        "value": value,
        "expires_in": 60
    }


@app.get("/cache/{key}")
def get_cache(key: str):
    value = redis_client.get(key)

    if value is None:
        return {"message": "Cache miss", "key": key}

    return {
        "message": "Cache hit",
        "key": key,
        "value": value
    }


@app.delete("/cache/{key}")
def delete_cache(key: str):
    redis_client.delete(key)

    return {
        "message": "Cache deleted successfully",
        "key": key
    }
# ---------------- RATE LIMITING DEMO ----------------

@app.get("/limited")
@limiter.limit("10/minute")
def limited_endpoint(request: Request):
    return {
        "message": "Request successful",
        "limit": "10 requests per minute"
    }
# ---------------- API VERSIONING ----------------

@app.get("/api/v1/students")
def get_students_v1():
    students = list(students_collection.find({}, {"_id": 0}))

    return {
        "version": "1.0",
        "students": students
    }


@app.get("/api/v2/students")
def get_students_v2():
    students = list(students_collection.find({}, {"_id": 0}))

    return {
        "version": "2.0",
        "total_students": len(students),
        "data": students
    }
# ---------------- POSTGRESQL TEST ----------------

@app.get("/postgres-status")
def postgres_status():
    try:
        conn = get_postgres_connection()
        conn.close()

        return {
            "message": "PostgreSQL connected successfully",
            "database": POSTGRES_DB
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"PostgreSQL connection failed: {str(e)}"
        )
    # ---------------- POSTGRESQL CREATE TABLE ----------------

@app.post("/postgres/create-table")
def create_student_table():
    conn = get_postgres_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY,
            name VARCHAR(100),
            age INTEGER,
            course VARCHAR(100)
        )
    """)

    conn.commit()
    cursor.close()
    conn.close()

    return {"message": "Students table created successfully"}
@app.post("/postgres/students")
def create_postgres_student(
    id: int,
    name: str,
    age: int,
    course: str
):
    conn = get_postgres_connection()
    cursor = conn.cursor()

    cursor.execute(
        "INSERT INTO students (id, name, age, course) VALUES (%s, %s, %s, %s)",
        (id, name, age, course)
    )

    conn.commit()
    cursor.close()
    conn.close()

    return {"message": "Student added to PostgreSQL successfully"}
# ---------------- POSTGRESQL READ ----------------

@app.get("/postgres/students")
def get_postgres_students():
    conn = get_postgres_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM students")
    rows = cursor.fetchall()

    students = []

    for row in rows:
        students.append({
            "id": row[0],
            "name": row[1],
            "age": row[2],
            "course": row[3]
        })

    cursor.close()
    conn.close()

    return {
        "message": "Students fetched successfully",
        "students": students
    }
# ---------------- POSTGRESQL UPDATE ----------------

@app.put("/postgres/students/{student_id}")
def update_postgres_student(
    student_id: int,
    name: str,
    age: int,
    course: str
):
    conn = get_postgres_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        UPDATE students
        SET name = %s, age = %s, course = %s
        WHERE id = %s
        """,
        (name, age, course, student_id)
    )

    conn.commit()

    if cursor.rowcount == 0:
        cursor.close()
        conn.close()
        raise HTTPException(status_code=404, detail="Student not found")

    cursor.close()
    conn.close()

    return {"message": "Student updated successfully"}
# ---------------- POSTGRESQL DELETE ----------------

@app.delete("/postgres/students/{student_id}")
def delete_postgres_student(student_id: int):
    conn = get_postgres_connection()
    cursor = conn.cursor()

    cursor.execute(
        "DELETE FROM students WHERE id = %s",
        (student_id,)
    )

    conn.commit()

    if cursor.rowcount == 0:
        cursor.close()
        conn.close()
        raise HTTPException(status_code=404, detail="Student not found")

    cursor.close()
    conn.close()

    return {"message": "Student deleted successfully"}