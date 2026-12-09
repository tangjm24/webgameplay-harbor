"""Shared, bounded retry policy for read-only judge requests."""
import os
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

def complete(payload, *, source=False):
    url=os.environ.get("Y8_JUDGE_URL","https://api.deepseek.com/v1").rstrip("/")+"/chat/completions"
    if os.environ.get("Y8_JUDGE_MODEL"):
        payload=dict(payload,model=os.environ["Y8_JUDGE_MODEL"])
        payload.setdefault("thinking",{"type":"disabled"})
    if source:payload=dict(payload,thinking={"type":"enabled"},reasoning_effort="max")
    retry=Retry(total=2,backoff_factor=1,status_forcelist=(429,502,503,504),allowed_methods={"POST"})
    with requests.Session() as session:
        session.mount("https://",HTTPAdapter(max_retries=retry))
        response=session.post(url,headers={"Authorization":"Bearer "+os.environ["Y8_JUDGE_KEY"]},json=payload,timeout=(15,360 if source else 150))
        response.raise_for_status()
        return response.json()

