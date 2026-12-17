import os, io, uuid, sqlite3, hashlib, secrets, re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from collections import defaultdict, deque
from threading import Lock
from time import monotonic
import numpy as np
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from dotenv import load_dotenv
from sqlalchemy import create_engine, text, insert, select, Integer, String, ForeignKey, DateTime, bindparam, LargeBinary, Text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from jose import jwt, JWTError

load_dotenv()
JWT_SECRET = os.getenv("JWT_SECRET") or secrets.token_urlsafe(48)
if os.getenv("ENVIRONMENT", "development").lower() == "production" and not os.getenv("JWT_SECRET"):
    raise RuntimeError("JWT_SECRET must be configured in production")

BASE = Path(__file__).resolve().parent
UPLOADS = BASE / "uploads"
UPLOADS.mkdir(exist_ok=True)
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(BASE / 'nexus_bi.db').as_posix()}")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})

class Base(DeclarativeBase):
    pass

class UserRecord(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    password: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

class SessionRecord(Base):
    __tablename__ = "sessions"
    token: Mapped[str] = mapped_column(String(2048), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)

class DatasetRecord(Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    column_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class AnalysisRecord(Base):
    __tablename__ = "analysis_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    dataset_id: Mapped[str] = mapped_column(String(32), index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class ReportRecord(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    dataset_id: Mapped[str] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class ActivityRecord(Base):
    __tablename__ = "user_activity"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    details: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class CompatRow(dict):
    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else super().__getitem__(key)

class CompatResult:
    def __init__(self, result): self.result = result
    def fetchone(self):
        row = self.result.mappings().first()
        return CompatRow(row) if row else None

class CompatConnection:
    def __init__(self): self.transaction = engine.begin()
    def __enter__(self): self.connection = self.transaction.__enter__(); return self
    def __exit__(self, typ, value, tb): return self.transaction.__exit__(typ, value, tb)
    def execute(self, query, params=()):
        values = {}
        def bind(_):
            key = f"p{len(values)}"
            values[key] = params[len(values)]
            return ":" + key
        query = re.sub(r"\?", bind, query) if params else query
        return CompatResult(self.connection.execute(text(query), values))

def connect():
    return CompatConnection()

def setup():
    if os.getenv("ENVIRONMENT", "development").lower() != "production":
        Base.metadata.create_all(engine)

setup()

app = FastAPI(
    title="NEXUS BI API",
    description="AI-Powered Business Intelligence Platform",
    version="2.0.0"
)

FRONTEND_ORIGINS = [origin.strip().rstrip("/") for origin in os.getenv("FRONTEND_URLS", "").split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

RATE_RULES = {"/api/login": (8, 60), "/api/register": (5, 3600), "/api/upload": (10, 3600), "/api/ask": (20, 60)}
_rate_events = defaultdict(deque)
_rate_lock = Lock()

@app.middleware("http")
async def limit_sensitive_requests(request: Request, call_next):
    rule = next((v for path, v in RATE_RULES.items() if request.url.path == path or request.url.path.startswith(path + "/")), None)
    if rule:
        limit, window = rule
        key = (request.client.host if request.client else "unknown", request.url.path.split("/")[2])
        now = monotonic()
        with _rate_lock:
            events = _rate_events[key]
            while events and now - events[0] >= window:
                events.popleft()
            if len(events) >= limit:
                return JSONResponse({"detail": "Too many requests. Please try again later."}, status_code=429, headers={"Retry-After": str(max(1, int(window - (now - events[0]))) )})
            events.append(now)
    return await call_next(request)

def record_activity(user_id: int, action: str, details: str = ""):
    with engine.begin() as connection:
        connection.execute(insert(ActivityRecord).values(user_id=user_id, action=action, details=details[:500]))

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
    try:
        jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except JWTError:
        raise HTTPException(401, "Session expired")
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
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized):
            raise ValueError("Enter a valid email address")
        return normalized

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        if not value.strip():
            raise ValueError("Name cannot be blank")
        return value.strip()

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
    except (sqlite3.IntegrityError, IntegrityError):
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
        token = jwt.encode({"sub": str(user["id"]), "exp": datetime.now(timezone.utc) + timedelta(hours=12), "jti": secrets.token_urlsafe(16)}, JWT_SECRET, algorithm="HS256")
        con.execute(
            "INSERT INTO sessions(token,user_id) VALUES(?,?)",
            (token, user["id"])
        )
    record_activity(user["id"], "login")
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
    record_activity(user["id"], "logout")
    return {"message": "Logged out"}

def load_dataset(dataset_id, user_id):
    with engine.connect() as connection:
        stored = connection.execute(
            text("SELECT filename, content FROM datasets WHERE id=:dataset_id AND user_id=:user_id"),
            {"dataset_id": dataset_id, "user_id": user_id},
        ).mappings().first()
    if stored:
        source = io.BytesIO(stored["content"])
        try:
            if Path(stored["filename"]).suffix.lower() in [".xlsx", ".xls"]:
                return pd.read_excel(source)
            return pd.read_csv(source)
        except Exception as exc:
            raise HTTPException(400, f"Unable to read dataset: {exc}")
    # Backward compatibility for datasets uploaded before database-backed storage.
    path = next((UPLOADS / f"{user_id}_{dataset_id}{suffix}" for suffix in (".csv", ".xlsx", ".xls") if (UPLOADS / f"{user_id}_{dataset_id}{suffix}").exists()), UPLOADS / f"{user_id}_{dataset_id}")
    if not path.exists():
        raise HTTPException(404, "Dataset not found")
    try:
        if path.suffix.lower() in [".xlsx", ".xls"]:
            return pd.read_excel(path)
        return pd.read_csv(path)
    except Exception as exc:
        raise HTTPException(400, f"Unable to read dataset: {exc}")

@app.get("/api/datasets")
def list_datasets(user=Depends(current_user)):
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT id, filename, row_count, column_count, created_at FROM datasets WHERE user_id=:user_id ORDER BY created_at DESC"), {"user_id": user["id"]}).mappings().all()
    return {"datasets": [dict(row) for row in rows]}

@app.get("/api/datasets/{dataset_id}/rows")
def dataset_rows(dataset_id: str, query: str = "", sort_by: str = "", descending: bool = False,
                 page: int = 1, page_size: int = 50, user=Depends(current_user)):
    df = load_dataset(dataset_id, user["id"])
    if query:
        mask = df.astype(str).apply(lambda column: column.str.contains(query, case=False, regex=False, na=False)).any(axis=1)
        df = df.loc[mask]
    if sort_by:
        if sort_by not in df.columns:
            raise HTTPException(400, "Unknown sort column")
        df = df.sort_values(sort_by, ascending=not descending, kind="stable", na_position="last")
    total = len(df)
    page = max(1, page)
    page_size = min(max(1, page_size), 200)
    rows = df.iloc[(page - 1) * page_size:page * page_size].fillna("").astype(str).to_dict("records")
    return {"columns": list(df.columns.astype(str)), "rows": rows, "total": total, "page": page, "page_size": page_size}

class CleanOptions(BaseModel):
    drop_duplicates: bool = True
    fill_numeric_missing: bool = False
    fill_text_missing: bool = False

@app.post("/api/datasets/{dataset_id}/clean")
def clean_dataset(dataset_id: str, options: CleanOptions, user=Depends(current_user)):
    df = load_dataset(dataset_id, user["id"])
    if options.drop_duplicates:
        df = df.drop_duplicates()
    if options.fill_numeric_missing:
        numeric = df.select_dtypes(include=np.number).columns
        df[numeric] = df[numeric].fillna(df[numeric].median())
    if options.fill_text_missing:
        categorical = df.select_dtypes(exclude=np.number).columns
        df[categorical] = df[categorical].fillna("")
    content = df.to_csv(index=False).encode("utf-8")
    with engine.begin() as connection:
        result = connection.execute(text("UPDATE datasets SET filename=:filename, content=:content, row_count=:rows, column_count=:columns WHERE id=:id AND user_id=:user_id"), {"filename": Path("processed-" + dataset_id + ".csv").name, "content": content, "rows": len(df), "columns": len(df.columns), "id": dataset_id, "user_id": user["id"]})
        if result.rowcount != 1:
            raise HTTPException(404, "Dataset not found")
    record_activity(user["id"], "dataset_cleaned", dataset_id)
    return {"rows": len(df), "columns": len(df.columns), "missing_values": int(df.isna().sum().sum())}

@app.get("/api/datasets/{dataset_id}/download")
def download_dataset(dataset_id: str, user=Depends(current_user)):
    df = load_dataset(dataset_id, user["id"])
    payload = df.to_csv(index=False).encode("utf-8")
    return StreamingResponse(io.BytesIO(payload), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=processed-dataset.csv"})

@app.delete("/api/datasets/{dataset_id}")
def delete_dataset(dataset_id: str, user=Depends(current_user)):
    with engine.begin() as connection:
        result = connection.execute(text("DELETE FROM datasets WHERE id=:id AND user_id=:user_id"), {"id": dataset_id, "user_id": user["id"]})
    if result.rowcount != 1:
        raise HTTPException(404, "Dataset not found")
    for path in UPLOADS.glob(f"{user['id']}_{dataset_id}.*"):
        path.unlink(missing_ok=True)
    record_activity(user["id"], "dataset_deleted", dataset_id)
    return {"message": "Dataset deleted"}

@app.post("/api/upload")
async def upload(file: UploadFile = File(...), user=Depends(current_user)):
    ext = Path(file.filename).suffix.lower()
    if ext not in [".csv", ".xlsx", ".xls"]:
        raise HTTPException(400, "Upload CSV or Excel files only")
    chunks = []
    total_bytes = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > 20 * 1024 * 1024:
            raise HTTPException(413, "Maximum file size is 20 MB")
        chunks.append(chunk)
    content = b"".join(chunks)

    dataset_id = uuid.uuid4().hex[:12]
    path = UPLOADS / f"{user['id']}_{dataset_id}{ext}"
    path.write_bytes(content)

    try:
        df = pd.read_excel(io.BytesIO(content)) if ext in [".xlsx", ".xls"] else pd.read_csv(io.BytesIO(content))
    except Exception:
        raise HTTPException(400, "Unable to parse the uploaded CSV or Excel file")
    if df.empty or len(df.columns) == 0:
        raise HTTPException(400, "The uploaded dataset is empty")
    if df.columns.duplicated().any():
        raise HTTPException(400, "Column names must be unique")
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO datasets (id,user_id,filename,content,row_count,column_count,created_at) VALUES (:id,:user_id,:filename,:content,:rows,:columns,:created_at)").bindparams(bindparam("created_at", type_=DateTime(timezone=True))), {"id": dataset_id, "user_id": user["id"], "filename": file.filename, "content": content, "rows": int(len(df)), "columns": int(len(df.columns)), "created_at": datetime.now(timezone.utc)})
    record_activity(user["id"], "dataset_upload", file.filename)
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

    corr = numeric.corr()
    correlation = {str(col): {str(other): (None if pd.isna(value) else round(float(value), 3)) for other, value in corr[col].items()} for col in corr.columns}
    anomaly_counts = {}
    for col in numeric.columns:
        q1, q3 = numeric[col].quantile([0.25, 0.75])
        spread = q3 - q1
        anomaly_counts[str(col)] = int(((numeric[col] < q1 - 1.5 * spread) | (numeric[col] > q3 + 1.5 * spread)).sum())

    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "missing_values": missing,
        "duplicate_rows": int(df.duplicated().sum()),
        "column_names": list(df.columns.astype(str)),
        "numeric_columns": list(numeric.columns.astype(str)),
        "statistics": statistics,
        "correlation": correlation,
        "anomaly_counts_iqr": anomaly_counts,
        "chart": chart,
        "preview": df.head(10).fillna("").astype(str).to_dict("records")
    }

@app.post("/api/ask/{dataset_id}")
def ask(dataset_id: str, data: Question, user=Depends(current_user)):
    df = load_dataset(dataset_id, user["id"])
    question = data.question.strip()
    if not question:
        raise HTTPException(400, "Enter a question")
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise HTTPException(503, "AI Advisor is not configured. Set OPENAI_API_KEY on the backend.")
    numeric = df.select_dtypes(include=np.number)
    context = {
        "rows": int(len(df)),
        "columns": [str(c) for c in df.columns],
        "missing_values": int(df.isna().sum().sum()),
        "numeric_statistics": numeric.describe().replace({np.nan: None}).round(3).to_dict(),
        "categorical_top_values": {
            str(col): df[col].astype(str).value_counts().head(8).to_dict()
            for col in df.select_dtypes(exclude=np.number).columns[:12]
        },
    }
    try:
        from openai import OpenAI
        response = OpenAI(api_key=api_key).responses.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            instructions=(
                "You are NEXUS BI, a careful business analyst. Base every factual claim "
                "on the supplied dataset context, state uncertainty, and never invent data. "
                "Answer in the language used by the user (English, Hindi, or Marathi). "
                "Give practical recommendations and explain their evidence."
            ),
            input=f"Dataset context (computed from the user's uploaded data): {context}\nQuestion: {question}",
        )
        answer = response.output_text
        if not answer:
            raise HTTPException(502, "The AI service returned an empty response.")
        with connect() as con:
            con.execute(
                "INSERT INTO analysis_history(user_id,dataset_id,summary,created_at) VALUES(?,?,?,?)",
                (user["id"], dataset_id, answer, datetime.now(timezone.utc).isoformat()),
            )
        record_activity(user["id"], "ai_question", dataset_id)
        return {"answer": answer, "mode": "OpenAI"}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "The AI service could not complete this request. Check backend AI configuration and try again.")

@app.get("/api/forecast/{dataset_id}")
def forecast(dataset_id: str, column: str = "", date_column: str = "", periods: int = 7,
             user=Depends(current_user)):
    df = load_dataset(dataset_id, user["id"])
    numeric = df.select_dtypes(include=np.number)
    if numeric.empty:
        raise HTTPException(400, "No numeric column available for forecasting")
    target = column or str(numeric.columns[0])
    if target not in numeric.columns:
        raise HTTPException(400, "Forecast column must be numeric")
    periods = min(max(periods, 1), 36)
    dates = date_column or ""
    if dates and dates not in df.columns:
        raise HTTPException(400, "Unknown date column")
    if not dates:
        for candidate in df.columns:
            if candidate in numeric.columns:
                continue
            parsed = pd.to_datetime(df[candidate], errors="coerce")
            if parsed.notna().mean() >= 0.8:
                dates = str(candidate)
                break
    time_series = bool(dates)
    if time_series:
        parsed = pd.to_datetime(df[dates], errors="coerce", utc=True)
        series = pd.DataFrame({"date": parsed, "value": df[target]}).dropna()
        series = series.groupby("date", as_index=True)["value"].sum().sort_index()
        if len(series) < 3:
            raise HTTPException(400, "At least 3 dated numeric observations are required")
        intervals = series.index.to_series().diff().dropna().dt.total_seconds().div(86400)
        median_days = max(float(intervals.median()), 1.0)
        frequency = pd.infer_freq(series.index) if len(series) >= 3 else None
        if frequency is not None and hasattr(frequency, "freqstr"):
            frequency = frequency.freqstr
        future_dates = pd.date_range(
            start=series.index[-1], periods=periods + 1,
            freq=frequency or pd.Timedelta(days=median_days),
        )[1:]
        origin = series.index[0]
        x = (series.index - origin).total_seconds().to_numpy().reshape(-1, 1) / 86400
        future_x = (future_dates - origin).total_seconds().to_numpy().reshape(-1, 1) / 86400
        values = series.astype(float).to_numpy()
        history_dates = [stamp.isoformat() for stamp in series.index[-60:]]
    else:
        values = numeric[target].dropna().astype(float).to_numpy()
        if len(values) < 3:
            raise HTTPException(400, "At least 3 numeric values are required")
        x = np.arange(len(values)).reshape(-1, 1)
        future_x = np.arange(len(values), len(values) + periods).reshape(-1, 1)
        future_dates = None
        history_dates = [str(i + 1) for i in range(max(0, len(values) - 60), len(values))]
    if len(values) < 3:
        raise HTTPException(400, "At least 3 observations are required")
    from sklearn.linear_model import LinearRegression
    model = LinearRegression().fit(x, values)
    predictions = model.predict(future_x)
    residual_error = float(np.sqrt(np.mean((values - model.predict(x)) ** 2)))
    return {
        "column": target,
        "date_column": dates or None,
        "time_series": time_series,
        "history_dates": history_dates,
        "history": [round(float(value), 3) for value in values[-60:]],
        "forecast_dates": [stamp.isoformat() for stamp in future_dates] if future_dates is not None else [str(i + 1) for i in range(len(values), len(values) + periods)],
        "forecast": [round(float(value), 3) for value in predictions],
        "confidence_interval_95": {
            "lower": [round(float(value - 1.96 * residual_error), 3) for value in predictions],
            "upper": [round(float(value + 1.96 * residual_error), 3) for value in predictions],
        },
        "method": "Date-aware linear regression" if time_series else "Linear regression over row order",
        "note": "Trend baseline only; seasonality, causal drivers, and structural breaks are not modeled. Confidence ranges use historical residual error and are approximate.",
    }


@app.get("/api/history")
def history(user=Depends(current_user)):
    with engine.connect() as connection:
        activities = connection.execute(select(ActivityRecord.action, ActivityRecord.details, ActivityRecord.created_at).where(ActivityRecord.user_id == user["id"]).order_by(ActivityRecord.created_at.desc()).limit(100)).mappings().all()
        reports = connection.execute(select(ReportRecord.id, ReportRecord.dataset_id, ReportRecord.created_at).where(ReportRecord.user_id == user["id"]).order_by(ReportRecord.created_at.desc()).limit(100)).mappings().all()
    return {"activity": [dict(item) for item in activities], "reports": [dict(item) for item in reports]}

@app.get("/api/report/{dataset_id}")
def report(dataset_id: str, user=Depends(current_user)):
    df = load_dataset(dataset_id, user["id"])
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    navy = colors.HexColor("#11162A")
    purple = colors.HexColor("#7657E8")
    ink = colors.HexColor("#24233A")
    muted = colors.HexColor("#72738A")
    left = 46
    y = height - 52
    pdf.setFillColor(navy)
    pdf.rect(0, height - 105, width, 105, fill=1, stroke=0)
    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 22)
    pdf.drawString(left, height - 57, "NEXUS BI")
    pdf.setFont("Helvetica", 11)
    pdf.drawString(left, height - 78, "Business intelligence report")
    pdf.setFillColor(ink)
    y = height - 135
    pdf.setFont("Helvetica-Bold", 15)
    pdf.drawString(left, y, "Executive summary")
    y -= 24
    numeric = df.select_dtypes(include=np.number)
    pdf.setFont("Helvetica", 10)
    summary = [
        f"Dataset: {Path(str(dataset_id)).name}",
        f"{len(df):,} records across {len(df.columns)} columns.",
        f"{int(df.isna().sum().sum()):,} missing values and {int(df.duplicated().sum()):,} duplicate rows.",
    ]
    for line in summary:
        pdf.drawString(left, y, line[:100])
        y -= 17
    y -= 8
    pdf.setFillColor(purple)
    pdf.setFont("Helvetica-Bold", 13)
    pdf.drawString(left, y, "Key metrics")
    y -= 20
    pdf.setFillColor(ink)
    pdf.setFont("Helvetica", 9)
    if numeric.empty:
        pdf.drawString(left, y, "No numeric columns were detected.")
        y -= 16
    else:
        for col in numeric.columns[:12]:
            series = numeric[col].dropna()
            if series.empty:
                continue
            line = f"{str(col)[:30]}  |  total {series.sum():,.2f}  |  average {series.mean():,.2f}  |  range {series.min():,.2f} to {series.max():,.2f}"
            pdf.drawString(left, y, line[:110])
            y -= 15
            if y < 150:
                pdf.showPage()
                y = height - 55
    if not numeric.empty:
        chart_col = numeric.columns[0]
        values = numeric[chart_col].dropna().astype(float).iloc[:40].tolist()
        if len(values) > 1 and y > 180:
            chart_x, chart_y, chart_w, chart_h = left, y - 135, width - 2 * left, 112
            pdf.setFillColor(purple)
            pdf.setFont("Helvetica-Bold", 12)
            pdf.drawString(left, y - 8, f"Observed trend: {str(chart_col)[:48]}")
            pdf.setStrokeColor(colors.HexColor("#DAD7E8"))
            pdf.rect(chart_x, chart_y, chart_w, chart_h, fill=0, stroke=1)
            low, high = min(values), max(values)
            span = high - low or 1
            pdf.setStrokeColor(purple)
            pdf.setLineWidth(1.8)
            path = pdf.beginPath()
            for index, value in enumerate(values):
                x_pos = chart_x + 8 + (chart_w - 16) * index / max(1, len(values) - 1)
                y_pos = chart_y + 8 + (chart_h - 16) * (value - low) / span
                if index == 0:
                    path.moveTo(x_pos, y_pos)
                else:
                    path.lineTo(x_pos, y_pos)
            pdf.drawPath(path)
            y = chart_y - 22
    with engine.connect() as connection:
        insight = connection.execute(
            select(AnalysisRecord.summary).where(
                AnalysisRecord.user_id == user["id"],
                AnalysisRecord.dataset_id == dataset_id,
            ).order_by(AnalysisRecord.created_at.desc()).limit(1)
        ).scalar_one_or_none()
    if y < 100:
        pdf.showPage()
        y = height - 55
    pdf.setFillColor(purple)
    pdf.setFont("Helvetica-Bold", 13)
    pdf.drawString(left, y, "Business recommendations")
    y -= 20
    pdf.setFillColor(ink)
    pdf.setFont("Helvetica", 9)
    recommendation = insight or "No AI recommendation is included. Run the AI Business Advisor with an OpenAI key configured to add data-grounded recommendations."
    for start in range(0, min(len(recommendation), 1400), 105):
        pdf.drawString(left, y, recommendation[start:start + 105].encode("ascii", "replace").decode("ascii"))
        y -= 14
        if y < 55:
            pdf.showPage()
            y = height - 55
    pdf.setFillColor(muted)
    pdf.setFont("Helvetica-Oblique", 8)
    pdf.drawString(left, 30, f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} | Forecasts and recommendations are decision support, not guarantees.")
    pdf.save()
    with engine.begin() as connection:
        connection.execute(insert(ReportRecord).values(user_id=user["id"], dataset_id=dataset_id))
    record_activity(user["id"], "report_generated", dataset_id)
    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=nexus-bi-report.pdf"},
    )
