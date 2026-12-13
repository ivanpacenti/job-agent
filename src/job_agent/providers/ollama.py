import os,json,httpx
from job_agent.config import provider, prompt
from job_agent.providers.schema import validate

URL=os.getenv("OLLAMA_URL","http://localhost:11434/api/chat")
def complete(client,prompt,schema,data,model):
    response = client.post(URL, timeout=httpx.Timeout(float(os.getenv("OLLAMA_TIMEOUT", "600")), connect=10), json={
        "model": model, "stream": False, "think": False, "format": schema,
        "options": {"temperature": 0, "num_ctx": 16384},
        "messages": [{"role": "system", "content": prompt},
                     {"role": "user", "content": json.dumps(data, ensure_ascii=False)}],
    })
    response.raise_for_status()
    value = json.loads(response.json()["message"]["content"].rsplit("</think>", 1)[-1])
    validate(value, schema)
    return value
