"""Public JSON feeds only. Never cache requests with credentials or personal data."""
from datetime import timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import json
import time
from urllib.parse import urlsplit

import httpx
from ..generation.assurance import save, digest


def retry_at(value: str, now: float, minimum: int) -> float:
    if value.isdecimal():
        return now + max(minimum,int(value))
    try:
        until=parsedate_to_datetime(value)
        if not until.tzinfo:
            until=until.replace(tzinfo=timezone.utc)
        return max(until.timestamp(),now+minimum)
    except (ValueError,TypeError,OverflowError):
        return now+minimum


class FeedCache:
    def __init__(self, client, folder: Path, settings: dict):
        self.client=client
        self.folder=folder
        self.ttl=max(0,int(settings.get('feed_ttl_seconds',1800)))
        self.cooldown=max(1,int(settings.get('cooldown_seconds',3600)))

    def get(self,url: str,*,timeout: int):
        now=time.time()
        path=self.folder/(digest(url)+'.json')
        host=self.folder/(digest(urlsplit(url).hostname)+'.pause')
        if path.exists() and now-path.stat().st_mtime<self.ttl:
            try:
                return httpx.Response(200,json=json.loads(path.read_text()),request=httpx.Request('GET',url))
            except ValueError:
                pass
        if host.exists() and float(host.read_text())>now:
            raise httpx.RequestError('Portale in pausa')
        try:
            response=self.client.get(url,timeout=timeout)
        except httpx.RequestError:
            save(host,now+self.cooldown)
            raise
        if response.status_code in (401,403,429) or response.status_code>=500:
            save(host,retry_at(response.headers.get('retry-after',''),now,self.cooldown))
        if response.status_code==200:
            save(path,response.json())
        return response
