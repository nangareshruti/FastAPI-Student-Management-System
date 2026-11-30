# FastAPI Student Management System

A comprehensive Student Management REST API built using **FastAPI**, featuring authentication, authorization, database integrations, caching, validation, file uploads, and advanced backend functionalities.

## 🚀 Features

- CRUD operations for student management
- Pydantic data validation
- User registration and login
- JWT authentication
- Refresh tokens
- Role-based authorization
- Pagination
- Filtering and sorting
- File upload
- Image upload
- Async endpoints
- Exception handling
- Custom exceptions
- Middleware
- CORS configuration
- Background tasks
- Environment variable configuration
- MongoDB integration
- PostgreSQL integration
- Redis caching with TTL
- Rate limiting
- API versioning (v1 and v2)

## 🛠️ Technologies Used

- Python
- FastAPI
- Pydantic
- MongoDB
- PostgreSQL
- Redis
- JWT
- REST API
- Git & GitHub

## 📦 Installation

### 1. Clone the repository

```bash
git clone https://github.com/nangareshruti/FastAPI-Student-Management-System.git
cd FastAPI-Student-Management-System
```

### 2. Create a virtual environment

```bash
python -m venv venv
```

### 3. Activate the virtual environment

**Windows:**

```bash
venv\Scripts\activate
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

## ⚙️ Configuration

Create a `.env` file in the project root and configure your environment variables, database credentials, and secret keys.

**Do not commit your `.env` file to GitHub.**

## ▶️ Run the Application

```bash
uvicorn main:app --reload
```

The server will start at:

http://127.0.0.1:8000

## 📚 API Documentation

FastAPI provides interactive API documentation.

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc

## 🗄️ Database Integrations

### MongoDB
Used for student data storage and CRUD operations.

### PostgreSQL
Implemented database connection and student CRUD operations.

### Redis
Implemented caching functionality with expiration (TTL).

## 🔐 Security Features

- JWT authentication
- Refresh token functionality
- Role-based access control
- Rate limiting
- Environment-based configuration

## 👩‍💻 Developer

**Shruti Nangare**

Computer Science Engineering Graduate | Backend Development | Python | FastAPI

GitHub: https://github.com/nangareshruti

---

⭐ If you find this project interesting, feel free to explore the repository!
