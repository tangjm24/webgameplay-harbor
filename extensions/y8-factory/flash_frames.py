"""Send original frames to the source judge using the configured image input API."""
import base64
import json
import mimetypes
import os
from judge_transport import complete

def inspect_frames(prompt, frames):
    content=[{"type":"text","text":prompt}]
    for frame in frames:
        mime=mimetypes.guess_type(frame.name)[0]
        encoded=base64.b64encode(frame.read_bytes()).decode("ascii")
        content.append({"type":"image_url","image_url":{"url":f"data:{mime};base64,{encoded}"}})
    for attempt in range(2):
        response=complete(dict(model=os.environ["Y8_JUDGE_MODEL"],messages=[dict(role="user",content=content)],response_format={"type":"json_object"}))
        try:
            parsed=json.loads(response["choices"][0]["message"]["content"])
        except json.JSONDecodeError:
            parsed=None
        if isinstance(parsed,dict) and parsed.get("state"):
            return dict(parsed,model=response["model"],request_id=response["id"])
        if attempt==0:content.append({"type":"text","text":"Return a JSON object with the required top-level state field. Use unknown if the frame is ambiguous."})
    raise ValueError("Flash returned two frame responses without a readable state")

