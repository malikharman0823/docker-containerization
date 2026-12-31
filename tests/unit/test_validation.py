"""Unit tests for Pydantic request/response models and error mapping."""
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from backend.main import Chat, Edit, Message, ModelHealth, NewSession, Rename, Session, call_model

pytestmark = pytest.mark.unit


def test_new_session_default_title():
    model = NewSession()
    assert model.title == "New chat"


def test_new_session_trims_whitespace():
    model = NewSession(title="   Project Q&A   ")
    assert model.title == "Project Q&A"


@pytest.mark.parametrize("bad_title", ["", "   ", "\t\n"])
def test_session_title_rejects_empty_and_whitespace(bad_title):
    with pytest.raises(ValidationError):
        NewSession(title=bad_title)
    with pytest.raises(ValidationError):
        Rename(title=bad_title)


def test_session_title_length_boundary():
    exact_max = "a" * 120
    assert Rename(title=exact_max).title == exact_max

    with pytest.raises(ValidationError):
        Rename(title="a" * 121)


@pytest.mark.parametrize("bad_text", ["", "   ", "\n\t  "])
def test_chat_and_edit_reject_empty_text(bad_text):
    with pytest.raises(ValidationError):
        Chat(message=bad_text)
    with pytest.raises(ValidationError):
        Edit(content=bad_text)


def test_chat_and_edit_trim_surrounding_whitespace():
    assert Chat(message="  Hello world  ").message == "Hello world"
    assert Edit(content="\nUpdated content\t").content == "Updated content"


@pytest.mark.parametrize("role", ["user", "assistant", "system"])
def test_message_accepts_valid_roles(role):
    msg = Message(
        id=uuid4(),
        session_id=uuid4(),
        role=role,
        content="hi",
        model_name=None,
        created_at=datetime.now(timezone.utc),
        metadata={},
    )
    assert msg.role == role


def test_message_rejects_invalid_role():
    with pytest.raises(ValidationError):
        Message(
            id=uuid4(),
            session_id=uuid4(),
            role="admin",
            content="hi",
            model_name=None,
            created_at=datetime.now(timezone.utc),
            metadata={},
        )


def test_session_and_model_health_schemas():
    now = datetime.now(timezone.utc)
    sess = Session(
        id=uuid4(),
        title="Valid",
        model_name="qwen2.5-coder:1.5b",
        status="active",
        started_at=now,
        last_activity_at=now,
        ended_at=None,
        metadata={},
    )
    assert sess.status == "active"

    health = ModelHealth(model="qwen2.5-coder:1.5b", reachable=True, installed=False)
    assert health.reachable is True
    assert health.installed is False


@pytest.mark.parametrize(
    "exc_cls,expected_status",
    [
        (TimeoutError, 504),
        (ConnectionError, 503),
        (RuntimeError, 502),
    ],
)
def test_call_model_maps_exceptions_to_http_status(exc_cls, expected_status):
    def boom():
        raise exc_cls("failure details")

    with pytest.raises(HTTPException) as exc_info:
        call_model(boom)
    assert exc_info.value.status_code == expected_status
    assert "failure details" in exc_info.value.detail
