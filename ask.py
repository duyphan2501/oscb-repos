import os
from google import genai
from google.genai import types
from utils.retry import gemini_with_retry

SYSTEM_PROMPT = """
You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply.
"""


def ask(question: str, store_name: str) -> str:
    model = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    response = gemini_with_retry(
        lambda: client.models.generate_content(
            model=model,
            contents=question,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                tools=[
                    types.Tool(
                        file_search=types.FileSearch(
                            file_search_store_names=[store_name]
                        )
                    )
                ],
            ),
        )
    )

    return response.text


if __name__ == "__main__":
    import sys
    from dotenv import load_dotenv
    load_dotenv()

    store_name = os.environ.get("FILE_SEARCH_STORE_NAME")
    if not store_name:
        sys.exit("No File Search Store found yet — run scripts/create_vector_store.py first.")

    question = sys.argv[1] if len(sys.argv) > 1 else "How do I add a YouTube video?"
    print(ask(question, store_name))
