from job_agent.config import provider
from job_agent.providers import openai,ollama

def gateway(stage):
    name,model=provider(stage)
    backend={"openai":openai,"ollama":ollama}[name]
    def ask(client,prompt,schema,data):
        return backend.complete(client,prompt,schema,data,model)
    return name,model,ask
