"""Cloud.ru OpenAI-compatible SSE reader. Never retries or exposes reasoning deltas."""
import json
import urllib.request

API="https://foundation-models.api.cloud.ru/v1"
MAX_EVENT=1_000_000

class IncompleteStream(Exception):
    pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def iter_sse(response):
    """Yield only complete SSE data events. SSE is UTF-8; ignore comments/metadata."""
    parts=[];size=0
    for raw in response:
        if len(raw)>MAX_EVENT:raise IncompleteStream("SSE event too large")
        line=raw.decode("utf-8").rstrip("\r\n")
        if not line:
            if parts:yield "\n".join(parts)
            parts=[];size=0
        elif line.startswith("data:"):
            value=line[5:]
            if value.startswith(" "):value=value[1:]
            size+=len(value)
            if size>MAX_EVENT:raise IncompleteStream("SSE event too large")
            parts.append(value)
    if parts:yield "\n".join(parts)

def parse_chunks(response):
    """Read real output text, not reasoning, and require explicit completion."""
    for event in iter_sse(response):
        if event.strip()=="[DONE]":return
        obj=json.loads(event)
        if not isinstance(obj,dict) or obj.get("error"):raise IncompleteStream("Provider stream error")
        choices=obj.get("choices") or []
        if not choices:continue
        choice=next((x for x in choices if isinstance(x,dict) and x.get("index",0)==0),None)
        if choice is None:continue
        delta=choice.get("delta") or {}
        if not isinstance(delta,dict):raise IncompleteStream("Invalid delta")
        content=delta.get("content")
        if content is not None and not isinstance(content,str):raise IncompleteStream("Invalid text delta")
        if content:yield content
        finish=choice.get("finish_reason")
        if finish in ("stop","length","content_filter"):return
        if finish is not None:raise IncompleteStream("Unsupported completion")
    raise IncompleteStream("Stream ended before completion")

def cloud_stream(key,body):
    payload={**body,"stream":True}
    req=urllib.request.Request(API+"/chat/completions",data=json.dumps(payload,ensure_ascii=False).encode(),
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json","Accept":"text/event-stream, application/json"})
    with urllib.request.build_opener(NoRedirect).open(req,timeout=60) as response:
        if response.headers.get("Content-Type","").split(";")[0].strip().lower()=="application/json":
            # Some providers return a full answer for the requested streaming call.
            # Accept that single answer only; do not make a second request.
            obj=json.loads(response.read(MAX_EVENT+1))
            content=obj["choices"][0]["message"]["content"]
            if not isinstance(content,str) or not content.strip():raise IncompleteStream("No text")
            yield content
            return
        yield from parse_chunks(response)
