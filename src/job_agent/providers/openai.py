import os,json,httpx
from job_agent.config import provider, prompt
from job_agent.providers.schema import validate

def complete(client,prompt,schema,data,model):
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise ValueError("OPENAI_API_KEY mancante nel file .env")
    response = client.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        follow_redirects=False, timeout=httpx.Timeout(180, connect=10),
        json={
            "model": model, "store": False,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "job_review", "strict": True, "schema": schema,
            }},
        },
    )
    if response.status_code in (401, 429):
        raise ValueError(f"OpenAI HTTP {response.status_code}: verifica chiave, credito e limiti API")
    response.raise_for_status()
    choices_list = response.json().get("choices")
    if not choices_list or choices_list[0].get("finish_reason") != "stop":
        raise ValueError("Risposta OpenAI incompleta")
    content = choices_list[0]["message"].get("content")
    if not content:
        raise ValueError("OpenAI non ha restituito la valutazione")
    usage = response.json().get("usage", {})
    if usage:
        print(f"  Token API: {usage.get('prompt_tokens')} input, "
              f"{usage.get('completion_tokens')} output", flush=True)
    result = json.loads(content)
    validate(result, schema)
    return result
