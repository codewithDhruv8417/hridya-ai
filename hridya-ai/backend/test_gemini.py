
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

# Load .env from the backend folder
env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=env_path, override=True)

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    print("ERROR: API key not found.")
    print("Env file:", env_path)
    print("File exists:", env_path.exists())
    raise SystemExit(1)

print("SUCCESS: API key loaded.")
print("Key length:", len(api_key))

try:
    response = requests.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": api_key},
        timeout=20
    )

    if response.ok:
        print("SUCCESS: Gemini API is working!")
        for model in response.json().get("models", [])[:5]:
            print(model.get("name"))
    else:
        print("Gemini API error:", response.status_code)
        print(response.text)

except requests.RequestException as error:
    print("Connection error:", error)
