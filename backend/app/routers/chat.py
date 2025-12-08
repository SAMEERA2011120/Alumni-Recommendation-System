from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from datetime import datetime
import os

from ..database import get_db
from .. import models, schemas

# NEW: Gemini + dotenv imports
from dotenv import load_dotenv
import google.generativeai as genai # type: ignore

# Load environment variables
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
print("DEBUG GEMINI_API_KEY prefix:", GEMINI_API_KEY[:8] if GEMINI_API_KEY else None)


if not GEMINI_API_KEY:
    print("⚠️ GEMINI_API_KEY not found in environment. Chat will not work.")
else:
    genai.configure(api_key=GEMINI_API_KEY)

router = APIRouter(
    prefix="/chat",
    tags=["Chat"]
)


# -----------------------------
# GEMINI-POWERED ANSWER (NO RULE-BASED)
# -----------------------------
def llm_answer(db: Session, student_id: int, alumni_id: int, user_message: str) -> str:
    """
    Uses Google Gemini to generate a smart reply,
    with context from previous messages in DB.
    """

    if not GEMINI_API_KEY:
        # If no key, we clearly tell user instead of fake answer
        return (
            "Gemini API key is not configured on the server, "
            "so I can't generate an AI answer right now. "
            "Please inform the admin."
        )

    # Load last 10 messages between this student and alumni from DB for context
    history_msgs = (
        db.query(models.Message)
        .filter(
            ((models.Message.sender_id == student_id) & (models.Message.receiver_id == alumni_id)) |
            ((models.Message.sender_id == alumni_id) & (models.Message.receiver_id == student_id))
        )
        .order_by(models.Message.created_at.asc())
        .all()
    )

    # Build conversation text
    convo = (
        "You are an experienced, friendly alumni mentor helping a student with career, skills, "
        "internships, projects and interviews. Answer clearly and practically. "
        "Use short paragraphs, no code unless the user asks for it.\n\n"
        "Conversation so far:\n"
    )

    for msg in history_msgs[-10:]:  # last 10 for context
        role = "Student" if msg.sender_type == "student" else "Mentor"
        convo += f"{role}: {msg.content}\n"

    convo += f"Student: {user_message}\nMentor:"

    
    
    try:
        model = genai.GenerativeModel(model_name="gemini-2.5-flash")


        response = model.generate_content(
        contents=convo
    )

        answer = (response.text or "").strip()

        if not answer:
            return "Hmm, I couldn't generate a response right now. Please try asking again in a different way."

        return answer

    except Exception as e:
        # 👇 DEBUG: print the exact Gemini error
        print("❌ Gemini error:", repr(e))
        return f"There was an error contacting the AI mentor: {e}"


# -----------------------------
# MAIN SEND ENDPOINT (LLM + DB)
# -----------------------------
@router.post("/send", response_model=schemas.ChatReply)
def send_message(
    body: schemas.ChatMessageCreate,
    db: Session = Depends(get_db)
):
    """
    Student sends a message to AI alumni mentor.
    We store the conversation in 'messages' and return an AI/LLM reply.
    """

    # 1) Validate student & alumni exist
    student = db.query(models.Student).filter(models.Student.id == body.student_id).first()
    alumni = db.query(models.Alumni).filter(models.Alumni.id == body.alumni_id).first()

    if not student or not alumni:
        raise HTTPException(status_code=404, detail="Student or Alumni not found")

    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    # 2) Store student's message
    msg_user = models.Message(
        sender_id=body.student_id,
        receiver_id=body.alumni_id,
        sender_type="student",
        receiver_type="alumni_ai",
        content=body.message,
    )
    db.add(msg_user)

    # 3) Generate AI reply via Gemini with DB history context
    ai_text = llm_answer(db, body.student_id, body.alumni_id, body.message)

    # 4) Store AI's reply
    msg_bot = models.Message(
        sender_id=body.alumni_id,
        receiver_id=body.student_id,
        sender_type="alumni_ai",
        receiver_type="student",
        content=ai_text,
    )
    db.add(msg_bot)

    db.commit()

    return schemas.ChatReply(reply=ai_text)


# -----------------------------
# HISTORY ENDPOINT
# -----------------------------
@router.get("/history", response_model=List[schemas.ChatMessageOut])
def get_chat_history(
    student_id: int,
    alumni_id: int,
    db: Session = Depends(get_db)
):
    """
    Return full chat history between this student and this (AI) alumni.
    """
    msgs = (
        db.query(models.Message)
        .filter(
            ((models.Message.sender_id == student_id) & (models.Message.receiver_id == alumni_id)) |
            ((models.Message.sender_id == alumni_id) & (models.Message.receiver_id == student_id))
        )
        .order_by(models.Message.created_at.asc())
        .all()
    )

    return msgs


@router.delete("/clear", status_code=200)
def clear_chat(student_id: int, alumni_id: int, db: Session = Depends(get_db)):
    """
    Deletes full chat history between this student and this AI alumni.
    """

    deleted = (
        db.query(models.Message)
        .filter(
            ((models.Message.sender_id == student_id) & (models.Message.receiver_id == alumni_id)) |
            ((models.Message.sender_id == alumni_id) & (models.Message.receiver_id == student_id))
        )
        .delete(synchronize_session=False)
    )

    db.commit()
    return {"success": True, "deleted_messages": deleted}
