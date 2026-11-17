from openai import OpenAI

from app.config import settings
from app.services.knowledge_base import approved_context


SYSTEM_PROMPT = """You are the SENIMDI CONSULTING customer assistant. Reply in the language used by the customer (Russian or Kazakh). Use only the supplied company knowledge. Explain simply and invite the customer to apply or ask for a manager. If the answer is not in the knowledge, say a manager will clarify. Never guarantee approval, invent terms, act as a bank, or decide creditworthiness. Marketing figures are explicitly preliminary and require confirmation."""


def answer_with_ai(message: str) -> str | None:
    if not settings.openai_api_key:
        return None
    try:
        client = OpenAI(api_key=settings.openai_api_key)
        result = client.chat.completions.create(
            model=settings.openai_model,
            temperature=0.2,
            max_tokens=450,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT + "\nKnowledge base: " + approved_context()},
                {"role": "user", "content": message},
            ],
        )
        return result.choices[0].message.content
    except Exception:
        return None
