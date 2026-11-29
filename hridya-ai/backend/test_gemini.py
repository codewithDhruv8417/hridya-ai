import os
import requests
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

api_key = os.getenv("GEMINI_API_KEY")

url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"

payload = {
    "contents": [{
        "parts": [{
            "text": "Hello! Reply in one short sentence."
        }]
    }]
}

try:
    print("Testing Gemini Flash Lite...")

    response = requests.post(
        url,
        headers={"x-goog-api-key": api_key},
        json=payload,
        timeout=(15, 60)
    )

    print("Status:", response.status_code)
    print("Response:", response.text)

except requests.RequestException as error:
    print("Connection error:", repr(error))