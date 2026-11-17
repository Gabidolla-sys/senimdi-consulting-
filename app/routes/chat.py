from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import ChatBackRequest, ChatMessage, ChatReply
from app.services.conversation_service import go_back, handle_message

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("/message", response_model=ChatReply)
def chat_message(payload: ChatMessage, db: Session = Depends(get_db)):
    return handle_message(db, payload.session_id, payload.message)


@router.post("/back", response_model=ChatReply)
def chat_back(payload: ChatBackRequest):
    return go_back(payload.session_id)
