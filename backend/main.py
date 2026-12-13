import os, io, uuid, sqlite3, hashlib, secrets
from datetime import datetime
from pathlib import Path

import pandas as pd
import numpy as np
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()

BASE = Path(__file__).resolve().parent
UPLOADS = BASE / "uploads"
UPLOADS.mkdir(exist_ok=True)
DB = BASE / "nexus_bi.db"

app = FastAPI(
    title="NEXUS BI API",
    description="AI-Powered Business Intelligence Platform",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

def connect():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def setup():
    with connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT, email TEXT UNIQUE, password TEXT,
            created_at TEXT
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS sessions(
            token TEXT PRIMARY KEY, user_id INTEGER
        )""")

setup()

def password_hash(password):
    salt = secrets.token_hex(16)
    hashed = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), 200000
    ).hex()
    return salt + "$" + hashed

def password_check(password, stored):
    try:
        salt, old_hash = stored.split("$")
        new_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), salt.encode(), 200000
        ).hex()
        return secrets.compare_digest(new_hash, old_hash)
    except Exception:
        return False

def current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Please login first")
    token = authorization.split(" ", 1)[1]
    with connect() as con:
        row = con.execute(
            "SELECT users.id, users.name, users.email FROM sessions "
            "JOIN users ON users.id=sessions.user_id WHERE token=?",
            (token,)
        ).fetchone()
    if not row:
        raise HTTPException(401, "Session expired")
    return dict(row)

class RegisterData(BaseModel):
    name: str
    email: str
    password: str

class LoginData(BaseModel):
    email: str
    password: str

class Question(BaseModel):
    question: str

@app.get("/")
def home():
    return {"project": "NEXUS BI", "status": "online", "version": "2.0.0"}

@app.get("/api/health")
def health():
    return {"status": "healthy", "time": datetime.now().isoformat()}

@app.post("/api/register")
def register(data: RegisterData):
    if len(data.password) < 8:
        raise HTTPException(400, "Password must contain at least 8 characters")
    try:
        with connect() as con:
            con.execute(
                "INSERT INTO users(name,email,password,created_at) VALUES(?,?,?,?)",
                (data.name.strip(), data.email.lower().strip(),
                 password_hash(data.password), datetime.now().isoformat())
            )
        return {"message": "Account created successfully"}
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Email already registered")

@app.post("/api/login")
def login(data: LoginData):
    with connect() as con:
        user = con.execute(
            "SELECT * FROM users WHERE email=?",
            (data.email.lower().strip(),)
        ).fetchone()
        if not user or not password_check(data.password, user["password"]):
            raise HTTPException(401, "Invalid email or password")
        token = secrets.token_urlsafe(32)
        con.execute(
            "INSERT INTO sessions(token,user_id) VALUES(?,?)",
            (token, user["id"])
        )
    return {
        "token": token,
        "user": {"name": user["name"], "email": user["email"]}
    }

@app.get("/api/me")
def me(user=Depends(current_user)):
    return user

@app.post("/api/logout")
def logout(user=Depends(current_user),
           authorization: str = Header(None)):
    token = authorization.split(" ", 1)[1]
    with connect() as con:
        con.execute("DELETE FROM sessions WHERE token=?", (token,))
    return {"message": "Logged out"}

def load_dataset(dataset_id, user_id):
    path = UPLOADS / f"{user_id}_{dataset_id}"
    if not path.exists():
        raise HTTPException(404, "Dataset not found")
    try:
        if path.suffix.lower() in [".xlsx", ".xls"]:
            return pd.read_excel(path)
        return pd.read_csv(path)
    except Exception as e:
        raise HTTPException(400, f"Unable to read dataset: {str(e)}")

@app.post("/api/upload")
async def upload(file: UploadFile = File(...), user=Depends(current_user)):
    ext = Path(file.filename).suffix.lower()
    if ext not in [".csv", ".xlsx", ".xls"]:
        raise HTTPException(400, "Upload CSV or Excel files only")
    content = await file.read()
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(413, "Maximum file size is 20 MB")

    dataset_id = uuid.uuid4().hex[:12]
    path = UPLOADS / f"{user['id']}_{dataset_id}{ext}"
    path.write_bytes(content)

    df = load_dataset(dataset_id, user["id"])
    return {
        "dataset_id": dataset_id,
        "filename": file.filename,
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "column_names": list(df.columns.astype(str))
    }

@app.get("/api/analyze/{dataset_id}")
def analyze(dataset_id: str, user=Depends(current_user)):
    df = load_dataset(dataset_id, user["id"])
    numeric = df.select_dtypes(include=np.number)
    missing = int(df.isna().sum().sum())

    statistics = {}
    for col in numeric.columns:
        statistics[str(col)] = {
            "mean": round(float(numeric[col].mean()), 2)
                    if numeric[col].notna().any() else 0,
            "min": round(float(numeric[col].min()), 2)
                   if numeric[col].notna().any() else 0,
            "max": round(float(numeric[col].max()), 2)
                   if numeric[col].notna().any() else 0,
            "sum": round(float(numeric[col].sum()), 2)
                   if numeric[col].notna().any() else 0
        }

    chart = {
        "labels": [str(x) for x in df.iloc[:30, 0].fillna("").tolist()],
        "series": {}
    }
    for col in numeric.columns[:5]:
        chart["series"][str(col)] = [
            float(x) if pd.notna(x) else 0
            for x in numeric[col].iloc[:30].tolist()
        ]

    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "missing_values": missing,
        "duplicate_rows": int(df.duplicated().sum()),
        "column_names": list(df.columns.astype(str)),
        "numeric_columns": list(numeric.columns.astype(str)),
        "statistics": statistics,
        "chart": chart,
        "preview": df.head(10).fillna("").astype(str).to_dict("records")
    }

@app.post("/api/ask/{dataset_id}")
def ask(dataset_id: str, data: Question, user=Depends(current_user)):
    df = load_dataset(dataset_id, user["id"])
    numeric = df.select_dtypes(include=np.number)
    question = data.question.strip()

    if not question:
        raise HTTPException(400, "Enter a question")

    summary = (
        f"Your dataset has {len(df)} rows and {len(df.columns)} columns. "
        f"It contains {int(df.isna().sum().sum())} missing values. "
    )

    if len(numeric.columns):
        totals = numeric.sum(numeric_only=True).to_dict()
        best = max(totals, key=totals.get)
        summary += (
            f"The largest numeric column total is {best}: "
            f"{round(float(totals[best]), 2)}. "
        )
        summary += "Numeric summary: " + str(
            numeric.describe().round(2).to_dict()
        )

    api_key = os.getenv("OPENAI_API_KEY")
    if api_key:
        try:
            from openai import OpenAI
            client = OpenAI(api_key=api_key)
            response = client.responses.create(
                model=os.getenv("OPENAI_MODEL", "gpt-5.5"),
                instructions=(
                    "You are NEXUS BI, a careful business data analyst. "
                    "Answer using the supplied dataset summary. "
                    "Do not invent facts. Explain limitations."
                ),
                input=f"Dataset summary: {summary}\nQuestion: {question}"
            )
            return {"answer": response.output_text, "mode": "AI"}
        except Exception as e:
            return {
                "answer": summary + "\nAI connection unavailable: " + str(e),
                "mode": "Local analysis"
            }

    return {
        "answer": summary +
        "\nThis is a local statistical analysis. Add an OpenAI API key "
        "to enable AI-generated business advice.",
        "mode": "Local analysis"
    }

@app.get("/api/forecast/{dataset_id}")
def forecast(dataset_id: str, user=Depends(current_user)):
    df = load_dataset(dataset_id, user["id"])
    numeric = df.select_dtypes(include=np.number)
    if numeric.empty:
        raise HTTPException(400, "No numeric column available for forecasting")

    col = numeric.columns[0]
    values = numeric[col].dropna().astype(float).tolist()
    if len(values) < 3:
        raise HTTPException(400, "At least 3 numeric values are required")

    x = np.arange(len(values))
    slope, intercept = np.polyfit(x, values, 1)
    predictions = [
        round(float(slope * i + intercept), 2)
        for i in range(len(values), len(values) + 7)
    ]
    return {
        "column": str(col),
        "history": [round(v, 2) for v in values[-30:]],
        "forecast": predictions,
        "method": "Linear trend estimate",
        "note": "Forecast is an estimate, not a guaranteed business outcome."
    }

@app.get("/api/report/{dataset_id}")
def report(dataset_id: str, user=Depends(current_user)):
    df = load_dataset(dataset_id, user["id"])
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 55

    pdf.setFont("Helvetica-Bold", 22)
    pdf.drawString(45, y, "NEXUS BI - Data Report")
    y -= 35
    pdf.setFont("Helvetica", 11)
    lines = [
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"Rows: {len(df)}",
        f"Columns: {len(df.columns)}",
        f"Missing values: {int(df.isna().sum().sum())}",
        f"Duplicate rows: {int(df.duplicated().sum())}",
        "",
        "COLUMN SUMMARY"
    ]
    for line in lines:
        pdf.drawString(45, y, line)
        y -= 20

    numeric = df.select_dtypes(include=np.number)
    for col in numeric.columns:
        if y < 65:
            pdf.showPage()
            y = height - 55
        pdf.drawString(
            45, y,
            f"{str(col)[:35]} | Mean: {numeric[col].mean():.2f} | "
            f"Min: {numeric[col].min():.2f} | Max: {numeric[col].max():.2f}"
        )
        y -= 18

    pdf.save()
    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=nexus-bi-report.pdf"}
    )
