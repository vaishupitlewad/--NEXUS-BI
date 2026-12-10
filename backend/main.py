from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title="NEXUS BI API",
    description="AI-Powered Business Intelligence Platform",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

@app.get("/")
def home():
    return {
        "status": "online",
        "project": "NEXUS BI",
        "message": "Backend API is running"
    }

@app.get("/api/health")
def health():
    return {"status": "healthy"}
