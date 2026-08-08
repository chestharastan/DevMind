import requests


OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen3-coder:latest"


def ask_ai(system_prompt: str, user_prompt: str) -> str:
    response = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "stream": False,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": user_prompt,
                },
            ],
        },
        timeout=600,
    )

    response.raise_for_status()

    return response.json()["message"]["content"]