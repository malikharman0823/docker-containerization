import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StringConstraints

from . import functions as db
from . import ollama, supabase


@asynccontextmanager
async def lifespan(app: FastAPI):
    supabase.init_client()
    try:
        app.state.startup_health = ollama.check_model_health()
        session = db.create_session("New chat", ollama.MODEL)
        app.state.session_id = session["id"]
        yield
    finally:
        supabase.close_client()


app = FastAPI(title=os.getenv("APP_NAME", "AI Chat Application"), lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(db.RecordMissing)
async def missing_record(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=404)


@app.exception_handler(db.DatabaseError)
async def database_error(request, exc):
    return JSONResponse({"detail": "Supabase request failed."}, status_code=503)


def call_model(operation, *args):
    try:
        return operation(*args)
    except TimeoutError as exc:
        raise HTTPException(504, str(exc)) from exc
    except ConnectionError as exc:
        raise HTTPException(503, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Title = Annotated[Text, StringConstraints(max_length=120)]


class Rename(BaseModel):
    title: Title


class NewSession(BaseModel):
    title: Title = "New chat"


class Session(Rename):
    id: UUID
    model_name: str
    status: str
    started_at: datetime
    last_activity_at: datetime
    ended_at: datetime | None
    metadata: dict


class Edit(BaseModel):
    content: Text


class Message(BaseModel):
    id: UUID
    session_id: UUID
    role: Literal["user", "assistant", "system"]
    content: str
    model_name: str | None
    created_at: datetime
    metadata: dict


class Chat(BaseModel):
    message: Text


class Reply(BaseModel):
    session_id: UUID
    user_message: Message
    assistant_message: Message
    model: str


class ModelHealth(BaseModel):
    model: str
    reachable: bool
    installed: bool


@app.get("/")
def home() -> dict[str, str]:
    return {"message": f"{app.title} running"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.post("/sessions", status_code=201)
def create_session(body: NewSession = NewSession()) -> Session:
    return db.create_session(body.title, ollama.MODEL)


@app.get("/sessions")
def sessions() -> list[Session]:
    return db.get_all_sessions()


@app.get("/sessions/current")
def current_session() -> Session:
    return db.get_session(app.state.session_id)


@app.get("/sessions/{session_id}")
def session(session_id: UUID) -> Session:
    return db.get_session(session_id)


@app.patch("/sessions/{session_id}")
def rename_session(session_id: UUID, body: Rename) -> Session:
    return db.update_session(session_id, body.model_dump())


@app.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: UUID):
    db.delete_session(session_id)
    return Response(status_code=204)


@app.post("/sessions/{session_id}/chat")
def chat(session_id: UUID, body: Chat) -> Reply:
    history = db.get_messages(session_id)
    user = db.create_message(session_id, "user", body.message)
    history.append(user)
    answer = call_model(ollama.generate_response, history)
    assistant = db.create_message(session_id, "assistant", answer, ollama.MODEL)
    return Reply(session_id=session_id, user_message=user,
                 assistant_message=assistant, model=ollama.MODEL)


@app.get("/sessions/{session_id}/messages")
def messages(session_id: UUID) -> list[Message]:
    return db.get_messages(session_id)


@app.patch("/messages/{message_id}")
def edit_message(message_id: UUID, body: Edit) -> Message:
    return db.update_message(message_id, body.content)


@app.delete("/messages/{message_id}", status_code=204)
def delete_message(message_id: UUID):
    db.delete_message(message_id)
    return Response(status_code=204)


@app.get("/model/health")
def model_health() -> ModelHealth:
    return ollama.check_model_health()


@app.get("/model/list")
def models() -> list[str]:
    return call_model(ollama.list_models)


@app.get("/model/current")
def current_model() -> dict[str, str]:
    return {"model": ollama.MODEL}
