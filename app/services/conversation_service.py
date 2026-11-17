import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from app.schemas import LeadCreate
from app.models import ConversationMessage
from app.services.ai_service import answer_with_ai
from app.services.knowledge_base import detect_language, format_faq_reply
from app.services.lead_service import LeadRateLimitError, create_lead

FIELDS = ["full_name", "phone", "business_type", "city", "business_age", "requested_amount", "purpose", "comments"]
QUESTIONS_RU = ["Как вас зовут?", "Укажите номер телефона для связи.", "У вас ИП, ТОО или другой тип бизнеса?", "В каком вы городе?", "Как давно зарегистрирован бизнес?", "Какую сумму финансирования рассматриваете (в тенге)?", "На какие цели планируете финансирование?", "Есть ли дополнительные комментарии? Если нет, напишите «нет»." ]
QUESTIONS_KK = ["Атыңыз кім?", "Байланыс телефоныңызды жазыңыз.", "Сізде ЖК, ЖШС немесе басқа бизнес түрі ме?", "Қай қаладасыз?", "Бизнесіңіз қашан тіркелді?", "Қанша қаржыландыру қажет (теңге)?", "Қаржыландыру мақсаты қандай?", "Қосымша пікіріңіз бар ма? Болмаса, «жоқ» деп жазыңыз."]
sessions: dict[str, dict] = defaultdict(dict)


def _reply(state: dict, text: str, **extra) -> dict:
    _record_message_for_state(state, "assistant", text)
    return {"reply": text, **extra}


def _record_message_for_state(state: dict, role: str, content: str) -> None:
    state.setdefault("history", []).append((role, content))


def _kazakh(text: str) -> bool:
    return detect_language(text) == "kk"


def _clean_amount(text: str) -> int | None:
    number = r"(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d+)(?:[.,]\d+)?"
    units = r"миллиард(?:а|ов)?|млрд\.?|миллион(?:а|ов)?|млн\.?|тысяч(?:а|и)?|тыс\.?"
    match = re.fullmatch(
        rf"\s*(?P<number>{number})\s*(?P<unit>{units})?\s*(?:тенге|тг\.?|₸)?\s*",
        text.casefold(),
    )
    if not match:
        return None
    raw_number = re.sub(r"[ \u00a0]", "", match.group("number")).replace(",", ".")
    try:
        amount = Decimal(raw_number)
    except InvalidOperation:
        return None
    unit = (match.group("unit") or "").rstrip(".")
    multiplier = 1
    if unit in {"тысяч", "тысяча", "тысячи", "тыс"}:
        multiplier = 1_000
    elif unit in {"миллион", "миллиона", "миллионов", "млн"}:
        multiplier = 1_000_000
    elif unit in {"миллиард", "миллиарда", "миллиардов", "млрд"}:
        multiplier = 1_000_000_000
    result = amount * multiplier
    if result <= 0 or result != result.to_integral_value():
        return None
    return int(result)


def go_back(session_id: str) -> dict:
    """Move an active intake to the previous answer, preserving earlier answers."""
    state = sessions.get(session_id)
    if not state or not state.get("active"):
        return {"reply": "Сейчас анкета не заполняется. Можно продолжить чат с помощником.", "application_active": False, "can_go_back": False}
    step = state.get("step", 0)
    ru = state.get("language", "ru") == "ru"
    if step <= 0:
        return {
            "reply": "Вы на первом вопросе. Ответьте на него, чтобы продолжить анкету." if ru else "Сіз бірінші сұрақтасыз. Өтінімді жалғастыру үшін жауап беріңіз.",
            "application_active": True,
            "can_go_back": False,
        }
    previous_step = step - 1
    state["answers"].pop(FIELDS[previous_step], None)
    state["step"] = previous_step
    question = QUESTIONS_RU[previous_step] if ru else QUESTIONS_KK[previous_step]
    reply = ("Вернёмся к предыдущему вопросу. " if ru else "Алдыңғы сұраққа оралайық. ") + question
    _record_message_for_state(state, "assistant", reply)
    return {"reply": reply, "application_active": True, "can_go_back": previous_step > 0}


def handle_message(db: Session, session_id: str, message: str, client_ip: str | None = None) -> dict:
    state = sessions[session_id]
    text = message.strip()
    _record_message_for_state(state, "user", text)
    lower = text.casefold()
    is_kk = _kazakh(text) or state.get("language") == "kk"
    state.setdefault("language", "kk" if is_kk else "ru")
    ru = state["language"] == "ru"
    hello = "Здравствуйте! Я виртуальный помощник SENIMDI CONSULTING. Помогу разобраться в услугах или оформить заявку. Чем могу помочь?" if ru else "Сәлеметсіз бе! Мен SENIMDI CONSULTING виртуалды көмекшісімін. Қызметтер туралы айтып, өтінім беруге көмектесемін. Қалай көмектесейін?"
    if any(word in lower for word in ("начать заявку", "оставить заявку", "оформить заявку", "заявку", "өтінім", "apply")):
        history = state.get("history", [])
        state.clear()
        state.update(language="kk" if is_kk else "ru", active=True, step=0, answers={}, history=history)
        opening = "Давайте оформим заявку, я буду задавать вопросы по одному. " + (QUESTIONS_RU[0] if not is_kk else QUESTIONS_KK[0])
        state.setdefault("history", []).append(("assistant", opening))
        return {"reply": opening, "application_active": True}
    if state.get("active"):
        step = state["step"]
        if FIELDS[step] == "phone" and sum(c.isdigit() for c in text) < 7:
            return _reply(state, "Пожалуйста, проверьте номер телефона." if ru else "Телефон нөмірін тексеріңіз.", application_active=True, can_go_back=step > 0)
        if FIELDS[step] == "requested_amount":
            amount = _clean_amount(text)
            if not amount or amount <= 0:
                return _reply(state, "Укажите сумму цифрами, например 5 000 000." if ru else "Соманы цифрмен жазыңыз, мысалы 5 000 000.", application_active=True, can_go_back=step > 0)
            state["answers"][FIELDS[step]] = amount
        else:
            state["answers"][FIELDS[step]] = "" if step == 7 and lower in {"нет", "жоқ", "no"} else text
        state["step"] += 1
        if state["step"] < len(FIELDS):
            q = QUESTIONS_RU[state["step"]] if ru else QUESTIONS_KK[state["step"]]
            return _reply(state, q, application_active=True, can_go_back=state["step"] > 0)
        answers = state["answers"]
        data = LeadCreate(**answers, conversation_summary=f"Заявка собрана через чат ({state['language']}).")
        try:
            lead = create_lead(db, data, client_ip=client_ip)
        except LeadRateLimitError as error:
            state["step"] = 7
            state["answers"].pop("comments", None)
            wait_minutes = max(1, (error.retry_after_seconds + 59) // 60)
            retry_message = (
                f"Слишком много заявок с этого номера. Попробуйте ещё раз примерно через {wait_minutes} мин."
                if ru else
                f"Бұл нөмірден өтінім тым жиі жіберілді. Шамамен {wait_minutes} минуттан кейін қайталап көріңіз."
            )
            return _reply(state, retry_message, application_active=True, can_go_back=True)
        history = state.get("history", [])
        state["lead_id"] = lead.id
        db.add_all([ConversationMessage(lead_id=lead.id, role=role, content=content) for role, content in history])
        final_reply = f"Спасибо! Заявка принята, менеджер свяжется с вами. Номер заявки: {lead.id}." if ru else f"Рақмет! Өтінім қабылданды, менеджер сізбен хабарласады. Өтінім нөмірі: {lead.id}."
        db.add(ConversationMessage(lead_id=lead.id, role="assistant", content=final_reply))
        db.commit()
        state.clear()
        return {"reply": final_reply, "application_active": False, "lead_id": lead.id}
    if any(word in lower for word in ("менеджер", "оператор", "человеком", "адаммен", "manager")):
        return _reply(state, "Хорошо. Оставьте заявку или номер для связи, и менеджер уточнит детали." if ru else "Жақсы. Өтінім немесе байланыс нөмірін қалдырыңыз, менеджер хабарласады.")
    if any(word in lower for word in ("привет", "здравств", "сәлем", "салем", "қайырлы")):
        return _reply(state, hello)
    faq = format_faq_reply(text, language=state["language"])
    if faq:
        return _reply(state, faq)
    ai = answer_with_ai(text)
    if ai:
        return _reply(state, ai)
    return _reply(state, "По этому вопросу менеджер уточнит актуальную информацию. Хотите оставить заявку?" if ru else "Бұл сұрақ бойынша менеджер нақты ақпаратты анықтайды. Өтінім қалдырғыңыз келе ме?")
