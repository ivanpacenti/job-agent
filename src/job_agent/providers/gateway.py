from job_agent.config import provider
from job_agent.providers import openai,ollama

def gateway(stage):
    name,model=provider(stage)
    backend={"openai":openai,"ollama":ollama}[name]
    def ask(client,prompt,schema,data):
        from .metrics import Meter
        meter=Meter(client,stage,name,model)
        try:
            result=backend.complete(meter,prompt,schema,data,model)
            meter.row['ok']=True
            return result
        finally:
            meter.save()
    return name,model,ask
