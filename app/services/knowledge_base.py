import json
import re

from app.config import settings


def load_knowledge() -> dict:
    try:
        with settings.knowledge_base_path.open(encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError):
        return {"business_name": "SENIMDI CONSULTING", "items": [], "disclaimer": "Менеджер уточнит актуальные условия."}


def detect_language(message: str) -> str:
    """Distinguish Kazakh from Russian using multiple orthographic signals."""
    text = message.casefold()
    distinctive = set(re.findall(r"[әіңғүұқөһ]", text))
    if len(distinctive) >= 2:
        return "kk"
    if re.search(r"\b(?:қызмет\w*|қандай\w*|сіз\w*|өтінім\w*|қаржыландыру\w*|жоқ|керек|компания(?:ңыз|мыз|сы|лары|ларыңыз))\b", text):
        return "kk"
    return "ru"


def format_faq_reply(message: str, language: str | None = None) -> str | None:
    text = message.casefold()
    kb = load_knowledge()
    items = kb.get("items", [])
    keywords = {
        "damu": ("даму", "dаму", "субсид", "гарантир", "8%", "7%"),
        "turnover": ("без оборот", "без выруч", "оборот жоқ", "айналымсыз", "25 млн", "25 миллион"),
        "services": ("услуг", "чем занимает", "что вы делаете", "консультац", "қызмет"),
        "eligibility": ("требован", "окэд", "oked", "год", "стаж", "кредитн", "талап"),
        "companies": ("ип", "тоо", "тұрақ", "компан", "предпринимател", "жк"),
    }
    match = next((key for key, words in keywords.items() if any(word in text for word in words)), None)
    if match:
        item = next((row for row in items if row.get("id") == match), None)
        if item:
            selected_language = language or detect_language(message)
            body = item.get("answer_kk" if selected_language == "kk" else "answer_ru", "")
            if not body.strip():
                return None
            disclaimer = kb.get("disclaimer_kk" if selected_language == "kk" else "disclaimer", "")
            return f"{body}\n\n{disclaimer}" if item.get("requires_confirmation") else body
    return None


def approved_context() -> str:
    kb = load_knowledge()
    return json.dumps(kb, ensure_ascii=False)
