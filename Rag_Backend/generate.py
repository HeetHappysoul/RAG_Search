import os

import config

NOT_FOUND = "I do not know based on the provided document."


def build_prompt(context: str, user_query: str) -> str:
    return f"""You are a precise assistant. Answer the question using ONLY the provided context. If the answer cannot be found in the context, reply with "{NOT_FOUND}"

Context:
{context}

Question:
{user_query}"""


def ask_gemini(prompt: str) -> str:
    """The only function that talks to Gemini. Replace it to use another provider."""
    from google import genai

    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set. See .env.example.")
    interaction = genai.Client(api_key=key).interactions.create(
        model=config.GEMINI_MODEL, input=prompt, store=False
    )
    return interaction.output_text


def generate_answer(context: str, user_query: str):
    try:
        answer = ask_gemini(build_prompt(context, user_query))
        return {"status": "success", "answer": answer}
    except Exception as e:  # noqa: BLE001 - the API reports any failure as JSON
        return {"status": "error", "message": str(e)}
