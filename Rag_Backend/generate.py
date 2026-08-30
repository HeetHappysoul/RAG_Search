import os
from dotenv import load_dotenv
from google import genai

# Load environment variables once
load_dotenv()

def generate_answer(context: str, user_query: str):
    try:
        my_key = os.getenv("GEMINI_API_KEY")
        client = genai.Client(api_key=my_key)
        
        prompt = f"""You are a precise assistant. Answer the question using ONLY the provided context. If the answer cannot be found in the context, reply with "I do not know based on the provided document."

        Context:
        {context}

        Question:
        {user_query}"""

        interaction = client.interactions.create(
            model="gemini-2.5-flash",
            input=prompt
        )
        
        # Return the success contract!
        return {"status": "success", "answer": interaction.text}
        
    except Exception as e:
        return {"status": "error", "message": str(e)}