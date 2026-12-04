"""Shared synchronous text generation for BlastTrace (Groq or local Ollama)."""
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / '.env')


def generate_text(prompt: str) -> str:
    provider = os.getenv('LLM_PROVIDER', 'groq').strip().lower()

    if provider == 'ollama':
        import ollama

        model = os.getenv('OLLAMA_MODEL', 'llama3:8b')
        host = os.getenv('OLLAMA_HOST')
        if host:
            result = ollama.Client(host=host).generate(model=model, prompt=prompt)
        else:
            result = ollama.generate(model=model, prompt=prompt)
        return result['response']

    if provider != 'groq':
        raise ValueError('LLM_PROVIDER must be groq or ollama.')

    key = os.getenv('GROQ_API_KEY', '').strip()
    if not key:
        raise RuntimeError('GROQ_API_KEY is missing. Set it in .env or choose LLM_PROVIDER=ollama.')

    model = os.getenv('GROQ_MODEL', 'openai/gpt-oss-120b').strip()
    payload = {
        'model': model,
        'messages': [{'role': 'user', 'content': prompt}],
        'stream': False,
    }
    if model in ('openai/gpt-oss-120b', 'openai/gpt-oss-20b'):
        payload['include_reasoning'] = False

    try:
        response = requests.post(
            'https://api.groq.com/openai/v1/chat/completions',
            headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'},
            json=payload,
            timeout=(10, 120),
        )
    except requests.RequestException as exc:
        raise RuntimeError(f'Groq request failed ({type(exc).__name__}). Check your network connection.') from None

    if not response.ok:
        hints = {
            400: 'Check model compatibility and input length.',
            401: 'Check GROQ_API_KEY.',
            403: 'Check API key permissions and model access.',
            404: 'Check GROQ_MODEL.',
            429: 'Rate limit reached. Retry after the limit resets.',
        }
        raise RuntimeError(f'Groq HTTP {response.status_code}. {hints.get(response.status_code, "Check Groq service status.")}')

    try:
        choice = response.json()['choices'][0]
        content = choice['message']['content']
    except (ValueError, KeyError, IndexError, TypeError):
        raise RuntimeError('Groq returned an invalid completion response.') from None

    if choice.get('finish_reason') == 'length':
        raise RuntimeError('Groq completion was truncated. Check the model output limit.')
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError('Groq returned no text completion.')
    return content
