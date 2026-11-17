import pytest

from app.services.conversation_service import _clean_amount
from app.services import knowledge_base


@pytest.mark.parametrize(("text", "expected"), [
    ("5 млн", 5_000_000),
    ("5 миллионов", 5_000_000),
    ("2,5 млн", 2_500_000),
    ("2.5 млн", 2_500_000),
    ("500 тыс.", 500_000),
    ("500 тысяч", 500_000),
    ("1 млрд", 1_000_000_000),
    ("1 500 000", 1_500_000),
    ("1500000", 1_500_000),
    ("2 500 000 тенге", 2_500_000),
])
def test_clean_amount_supports_russian_scale_suffixes(text, expected):
    assert _clean_amount(text) == expected


@pytest.mark.parametrize("text", [
    "примерно пять миллионов", "5 млн и ещё 2", "1,5", "1 50 000",
    "0", "-5 млн", "5.5.5 млн", "млн", "5 долларов",
])
def test_clean_amount_rejects_ambiguous_or_invalid_input(text):
    assert _clean_amount(text) is None


def test_chat_fallback_without_openai_key(client):
    response = client.post("/api/chat/message", json={"session_id": "faq-1", "message": "Здравствуйте"})
    assert response.status_code == 200
    assert "SENIMDI CONSULTING" in response.json()["reply"]
    unknown = client.post("/api/chat/message", json={"session_id": "faq-2", "message": "Что будет с рынком завтра?"})
    assert "менеджер" in unknown.json()["reply"].lower()


def test_unknown_kazakh_question_falls_back_to_manager_in_kazakh(client):
    response = client.post("/api/chat/message", json={"session_id": "faq-kk-unknown", "message": "Ертең нарықта не өзгереді?"})
    assert response.status_code == 200
    assert "менеджер" in response.json()["reply"].casefold()


def test_faq_uses_russian_answer_for_russian_question(monkeypatch):
    monkeypatch.setattr(knowledge_base, "load_knowledge", lambda: {
        "items": [{"id": "services", "answer_ru": "Русский ответ", "answer_kk": "Қазақша жауап"}],
    })
    assert knowledge_base.format_faq_reply("Что вы делаете?") == "Русский ответ"


def test_faq_uses_kazakh_answer_for_kazakh_question(monkeypatch):
    monkeypatch.setattr(knowledge_base, "load_knowledge", lambda: {
        "items": [{"id": "services", "answer_ru": "Русский ответ", "answer_kk": "Қазақша жауап"}],
    })
    assert knowledge_base.format_faq_reply("Қызметтеріңіз қандай?") == "Қазақша жауап"


@pytest.mark.parametrize(("question", "expected_phrase"), [
    ("Компанияңыз банк па?", "банк емес"),
    ("Айналымсыз қаржыландыру мүмкін бе?", "Алдын ала материалдарда"),
    ("Даму бағдарламасы бойынша шарттар қандай?", "менеджерден нақтылаңыз"),
    ("Бизнеске қандай талаптар бар?", "қаржыландыру ұйымына байланысты"),
    ("Қызметтеріңіз қандай?", "қаржыландыру мүмкіндіктері бойынша кеңес береміз"),
])
def test_important_kazakh_faq_topics_use_kazakh_text(question, expected_phrase):
    reply = knowledge_base.format_faq_reply(question)
    assert reply is not None
    assert expected_phrase.casefold() in reply.casefold()
    assert "Маңызды:" in reply or question.startswith("Қызмет") or question.startswith("Компания")


def test_kazakh_damu_answer_does_not_repeat_unverified_rates():
    reply = knowledge_base.format_faq_reply("Даму бағдарламасы бойынша шарттар қандай?")
    assert reply is not None
    assert "8%" not in reply and "7%" not in reply
    assert "Маңызды:" in reply


def test_russian_faq_keeps_russian_disclaimer():
    reply = knowledge_base.format_faq_reply("Что известно о программе Даму?")
    assert reply is not None
    assert "Важно:" in reply
    assert "Маңызды:" not in reply


def test_missing_kazakh_faq_translation_uses_safe_chat_fallback(client, monkeypatch):
    monkeypatch.setattr(knowledge_base, "load_knowledge", lambda: {
        "items": [{"id": "services", "answer_ru": "Русский ответ"}],
    })
    response = client.post("/api/chat/message", json={"session_id": "faq-no-kk", "message": "Қызметтеріңіз қандай?"})
    assert response.status_code == 200
    assert "Русский ответ" not in response.json()["reply"]
    assert "менеджер" in response.json()["reply"].lower()


def test_chat_application_completes_and_saves_lead(client, manager_headers):
    sid = "application-1"
    sequence = ["Хочу оставить заявку", "Айгерим Тест", "+7 700 000 00 01", "ИП", "Алматы", "2 года", "5 000 000", "Оборотные средства", "нет"]
    final = None
    for message in sequence:
        final = client.post("/api/chat/message", json={"session_id": sid, "message": message})
        assert final.status_code == 200
    assert final.json()["lead_id"] is not None
    leads = client.get("/api/leads", headers=manager_headers).json()
    assert len(leads) == 1
    detail = client.get(f"/api/leads/{final.json()['lead_id']}", headers=manager_headers).json()
    transcript = detail["messages"]
    assert any(m["role"] == "user" and m["content"] == "Айгерим Тест" for m in transcript)
    assert any(m["role"] == "assistant" and "менеджер свяжется" in m["content"] for m in transcript)


def test_chat_shows_friendly_rate_limit_and_keeps_application_retriable(client, manager_headers):
    base = {
        "full_name": "Демо Клиент Лимит",
        "phone": "+7 700 000 00 07",
        "business_type": "ИП",
        "city": "Алматы",
        "business_age": "2 года",
        "requested_amount": 1_000_000,
        "comments": "",
    }
    for purpose in ("Оборотные средства", "Оборудование", "Закупки"):
        assert client.post("/api/leads", json={**base, "purpose": purpose}).status_code == 201

    sid = "application-phone-rate-limit"
    for message in ["Хочу оставить заявку", "Демо Клиент Лимит", "+7 700 000 00 07", "ИП", "Алматы", "2 года", "1 млн", "Новая услуга", "нет"]:
        response = client.post("/api/chat/message", json={"session_id": sid, "message": message})
    assert response.status_code == 200
    assert response.json()["application_active"] is True
    assert "слишком много заявок" in response.json()["reply"].casefold()
    assert len(client.get("/api/leads", headers=manager_headers).json()) == 3


def test_chat_back_edits_previous_answer_and_preserves_earlier_values(client, manager_headers):
    sid = "application-back-1"
    client.post("/api/chat/message", json={"session_id": sid, "message": "Хочу оставить заявку"})
    client.post("/api/chat/message", json={"session_id": sid, "message": "Айгерим Тест"})
    client.post("/api/chat/message", json={"session_id": sid, "message": "+7 700 000 00 01"})
    back = client.post("/api/chat/back", json={"session_id": sid})
    assert back.status_code == 200
    assert back.json()["application_active"] is True
    assert "номер телефона" in back.json()["reply"].lower()
    client.post("/api/chat/message", json={"session_id": sid, "message": "+7 700 000 00 03"})
    for message in ["ИП", "Алматы", "2 года", "5 000 000", "Оборотные средства", "нет"]:
        final = client.post("/api/chat/message", json={"session_id": sid, "message": message})
    assert final.status_code == 200
    lead_id = final.json()["lead_id"]
    detail = client.get(f"/api/leads/{lead_id}", headers=manager_headers).json()
    assert detail["full_name"] == "Айгерим Тест"
    assert detail["phone"] == "+7 700 000 00 03"


def test_chat_back_on_first_step_keeps_chat_active(client):
    sid = "application-back-first"
    client.post("/api/chat/message", json={"session_id": sid, "message": "Хочу оставить заявку"})
    back = client.post("/api/chat/back", json={"session_id": sid})
    assert back.status_code == 200
    assert back.json()["application_active"] is True
    assert back.json()["can_go_back"] is False
    assert "первом вопросе" in back.json()["reply"].lower()
