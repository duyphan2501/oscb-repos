import os
from google import genai


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv()

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    store = client.file_search_stores.create(
        config={"display_name": "optibot-support-docs"}
    )
    print(store.name)


if __name__ == "__main__":
    main()