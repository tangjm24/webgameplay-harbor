"""Trial-local Messages endpoint for Claude Code backed by Sorux Responses."""
import json
import secrets
from contextlib import asynccontextmanager

import httpx
from aiohttp import web

UPSTREAM = "https://app.soruxgpt.com/api/codex/responses"


def parts(content):
    return [{"type": "text", "text": content}] if isinstance(content, str) else content


def input_part(block):
    if block["type"] == "text":
        return {"type": "input_text", "text": block["text"]}
    if block["type"] == "image" and block["source"]["type"] == "base64":
        src = block["source"]
        return {"type": "input_image", "image_url": f"data:{src['media_type']};base64,{src['data']}"}
    raise ValueError("Unsupported input block: " + block["type"])


def responses_request(body, model):
    items = []
    for message in body["messages"]:
        role = message["role"]
        for block in parts(message["content"]):
            kind = block["type"]
            if kind == "tool_use":
                items.append(dict(type="function_call", call_id=block["id"], name=block["name"],
                                  arguments=json.dumps(block["input"])))
            elif kind == "tool_result":
                output = [input_part(p) for p in parts(block.get("content", ""))]
                if block.get("is_error"):
                    output.insert(0, dict(type="input_text", text="Tool execution failed."))
                items.append(dict(type="function_call_output", call_id=block["tool_use_id"], output=output))
            elif role == "assistant" and kind == "text":
                items.append(dict(role=role, content=block["text"]))
            else:
                items.append(dict(role=role, content=[input_part(block)]))
    tools = [dict(type="function", name=t["name"], description=t.get("description",""),
                  parameters=t["input_schema"], strict=False) for t in body.get("tools", [])]
    choice = body.get("tool_choice", {}).get("type","auto")
    choice = {"any":"required", "tool":{"type":"function","name":body.get("tool_choice",{}).get("name")}}.get(choice,choice)
    return dict(model=model, store=False, stream=True, reasoning={"effort":"high"}, tools=tools,
                tool_choice=choice, input=items,
                instructions="\n".join(b["text"] for b in parts(body.get("system",""))))


def translate_answer(response, model):
    blocks = []
    for item in response["output"]:
        if item["type"] == "function_call":
            blocks.append(dict(type="tool_use", id=item["call_id"], name=item["name"],
                               input=json.loads(item["arguments"])))
        elif item["type"] == "message":
            for part in item["content"]:
                if part["type"] in ("output_text","refusal"):
                    blocks.append(dict(type="text", text=part.get("text") or part.get("refusal","")))
    reason = "tool_use" if any(b["type"]=="tool_use" for b in blocks) else "end_turn"
    if response.get("status")=="incomplete":
        reason="max_tokens"
    usage=response.get("usage") or {}
    return dict(id=response["id"],type="message",role="assistant",model=model,content=blocks,
                stop_reason=reason,stop_sequence=None,
                usage={k:usage.get(k,0) for k in ("input_tokens","output_tokens")})


def stream_events(msg):
    yield "message_start", {"message":dict(msg,content=[],stop_reason=None)}
    for i,block in enumerate(msg["content"]):
        is_tool=block["type"]=="tool_use"
        initial=dict(block,input={}) if is_tool else dict(block,text="")
        delta=(dict(type="input_json_delta",partial_json=json.dumps(block["input"])) if is_tool
               else dict(type="text_delta",text=block["text"]))
        yield "content_block_start", dict(index=i,content_block=initial)
        yield "content_block_delta", dict(index=i,delta=delta)
        yield "content_block_stop", dict(index=i)
    yield "message_delta", dict(delta={"stop_reason":msg["stop_reason"],"stop_sequence":None},usage=msg["usage"])
    yield "message_stop", {}


@asynccontextmanager
async def messages_bridge(model, key, log_path):
    local_key=secrets.token_urlsafe(32)
    async with httpx.AsyncClient(timeout=httpx.Timeout(180,connect=15), follow_redirects=False) as client:
        async def messages(req):
            if not secrets.compare_digest(req.headers.get("x-api-key",""),local_key):
                raise web.HTTPUnauthorized()
            body=await req.json()
            try:
                packet=responses_request(body,model)
                async with client.stream("POST",UPSTREAM,json=packet,headers={"Authorization":"Bearer "+key}) as upstream:
                    upstream.raise_for_status()
                    async for line in upstream.aiter_lines():
                        if not line.startswith("data: ") or line=="data: [DONE]": continue
                        event=json.loads(line[6:])
                        if event["type"] in ("response.completed","response.incomplete"):
                            answer=translate_answer(event["response"],model)
                            break
                        if event["type"] in ("error","response.failed"):
                            raise ValueError("Upstream returned "+event["type"])
                    else:
                        raise ValueError("Upstream stream ended without a final response")
            except (ValueError,KeyError,httpx.HTTPError) as exc:
                detail=(f"Upstream HTTP {exc.response.status_code}" if isinstance(exc,httpx.HTTPStatusError)
                        else type(exc).__name__+": "+str(exc)[:180])
                with log_path.open("a",encoding="utf-8") as log:
                    print(json.dumps({"error":detail.replace(key,"[redacted]")}),file=log)
                return web.json_response({"type":"error","error":{"type":"api_error","message":detail.replace(key,"[redacted]")}},status=502)
            with log_path.open("a",encoding="utf-8") as log:
                images=sum(p.get("type")=="input_image" for item in packet["input"]
                           for p in (item.get("output") or item.get("content") or []) if isinstance(p,dict))
                print(json.dumps({"model":model,"history_images":images,"stop_reason":answer["stop_reason"],
                                  "tools":[b["name"] for b in answer["content"] if b["type"]=="tool_use"]}),file=log)
            if not body.get("stream"): return web.json_response(answer)
            payload="".join(f"event: {tag}\ndata: {json.dumps(dict(data,type=tag))}\n\n"
                            for tag,data in stream_events(answer))
            return web.Response(text=payload,content_type="text/event-stream")
        app=web.Application(client_max_size=128*1024**2)
        app.router.add_post("/v1/messages",messages)
        runner=web.AppRunner(app,access_log=None,shutdown_timeout=2)
        await runner.setup()
        try:
            site=web.TCPSite(runner,"127.0.0.1",0)
            await site.start()
            yield f"http://127.0.0.1:{runner.addresses[0][1]}",local_key
        finally:
            await runner.cleanup()
