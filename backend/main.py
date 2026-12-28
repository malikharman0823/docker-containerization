from fastapi import FastAPI

app = FastAPI(title="Task Manager API")

@app.get("/")
def home():
    return {"message": "Task Manager API running"}

@app.get("/health")
def health():
    return {"status": "healthy"}
