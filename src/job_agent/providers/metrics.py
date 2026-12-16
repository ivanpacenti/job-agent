"""Append call metadata only, including retries. No prompts, keys or completions."""
from contextvars import ContextVar
import json
from datetime import datetime, timezone
from time import perf_counter
import warnings
from job_agent.config import ROOT


batch_client = ContextVar('batch_client',default=None)


# Standard USD per million tokens, uncached input / cached input / output.
RATES = {'gpt-6.2-sol': (2., .10, 10.), 'gpt-6.1-terra': (1., .05, 5.),
         'gpt-5.4-mini': (.75, .075, 4.5), 'gpt-5.4': (2.5, .25, 15)}


def usage(provider,model,body):
    if provider=='ollama':
        return dict(input=body.get('prompt_eval_count'),output=body.get('eval_count'),
                    load_ns=body.get('load_duration'),estimated_usd=0.0)
    data=body.get('usage') or {}
    n,m=data.get('prompt_tokens'),data.get('completion_tokens')
    cached=(data.get('prompt_tokens_details') or {}).get('cached_tokens',0) or 0
    cost=None
    if model in RATES and n is not None and m is not None:
        if model.startswith('gpt-6') and n >= 272000:
            return dict(input=n,output=m,cached=cached,estimated_usd=None)
        inp,hit,out=RATES[model]
        if model=='gpt-5.4' and n>272000:
            inp,hit,out=inp*2,hit*2,out*1.5
        cost=round(((n-cached)*inp+cached*hit+m*out)/1e6,9)
    return dict(input=n,output=m,cached=cached,estimated_usd=cost)


class Meter:
    def __init__(self,client,stage,provider,model):
        self.client=client
        self.row=dict(stage=stage,provider=provider,model=model,ok=False,
                      timestamp=datetime.now(timezone.utc).isoformat(),
                      **usage(provider,model,{}))
        self.start=perf_counter()

    def post(self,*args,**kwargs):
        calls = draft_calls.get()
        if (calls and calls['limit'] and self.row['provider']=='openai'
                and self.row['model'] not in RATES):
            raise DraftBudgetExceeded("Prezzo del modello sconosciuto")
        if calls is not None and calls['count'] >= calls.get('max_calls', float('inf')):
            raise DraftBudgetExceeded("Limite chiamate per bozza raggiunto")
        if calls is not None and calls["limit"] and calls["spent"] >= calls["limit"]:
            raise DraftBudgetExceeded("Soglia di spesa bozza raggiunta")
        response=(batch_client.get() or self.client).post(*args,**kwargs)
        self.row['http_status']=response.status_code
        try:
            self.row.update(usage(self.row['provider'],self.row['model'],response.json()))
        except (ValueError,TypeError,AttributeError):
            pass
        if calls is not None:
            cost = self.row.get("estimated_usd")
            calls.setdefault('tokens',[]).append({k:self.row.get(k) for k in
                ('model','stage','input','cached','output','estimated_usd','http_status')})
            calls["count"] += 1
            calls["spent"] += cost or 0
            calls["unknown"] |= cost is None
            if calls["limit"] and cost is None:
                raise DraftBudgetExceeded("Costo sconosciuto con soglia attiva")
        return response

    def save(self):
        self.row['seconds']=round(perf_counter()-self.start,4)
        try:
            path=ROOT/'data/provider-calls.jsonl'
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('a') as stream:
                stream.write(json.dumps(self.row)+'\n')
        except OSError as exc:
            warnings.warn(f'Metriche non salvate: {exc}')


# Context-local accounting also covers calls made with separate writer clients.
draft_calls = ContextVar('draft_calls', default=None)

class DraftBudgetExceeded(ValueError):
    pass
