"""Local stdio MCP adapter for the desktop studio."""
import inspect
import json
from pathlib import Path
import sys
import library as lib
import providers as api
import online

def import_image(role, path):
    return lib.import_picture(Path(path),[lib.draft(role)["name"]])

def choose_image(role, image):
    if not any(r["file"]==image for r in lib.read(lib.INDEX)):
        raise ValueError("Choose a file from the image index")
    return lib.update(role,image=image,model="")

def use_model(role, path):
    lib.model_files(path)
    return lib.update(role,model=str(Path(path).resolve()))

def set_character(role, name, work, aliases=None):
    return lib.update(role,name=name,work=work,aliases=aliases or [])

def list_images(role="", kind=""):
    label=lib.draft(role)["name"] if role else ""
    return [r for r in lib.read(lib.INDEX) if (not label or label in r["characters"]) and (not kind or kind in r["types"])]

def gallery():
    return lib.gallery()

TOOLS={
    "online_status":(online.status,"Check optional online text model status locally. No credentials returned.",""),
    "online_text":(online.request_text,"Send explicitly supplied text to the configured external service if enabled. Task selects dialogue, emotion or translation model.",""),
    "transcribe_japanese":(api.recognize,"Transcribe local Japanese audio offline.",""),
    "local_picture":(api.local_picture,"Generate an image offline, optionally based on a library picture.",""),
    "set_character":(set_character,"Save a character draft by ID","aliases"),
    "discover_sources":(api.discover,"Find sources for a character. Brave Search is used when configured.",""),
    "collect_images":(api.collect,"Download images from explicit public URLs and save the acquisition journal.","urls"),
    "collect_fgo_audio":(api.collect_audio,"Download unreviewed Japanese game voice clips and matching metadata.",""),
    "import_image":(import_image,"Import a local image into the flat library.",""),
    "list_images":(list_images,"List local images and provenance, optionally filtered by role and type.",""),
    "choose_image":(choose_image,"Set a draft's portrait using a path from list_images.",""),
    "generate_chibi":(api.chibi,"Run a trusted local ComfyUI API workflow with one selected reference image.",""),
    "resume_chibi":(api.finish_chibi,"Retrieve outputs from an existing ComfyUI job.",""),
    "import_voice":(lib.add_voice,"Import Japanese audio, Chinese subtitle and trigger event.",""),
    "translate":(api.translate,"Translate a Chinese line into an editable Japanese draft.",""),
    "synthesize_voice":(api.synth,"Generate Japanese speech from the chosen reference, then add it to the draft.",""),
    "import_model":(use_model,"Attach a Cubism model3.json and verify referenced files.",""),
    "attach_motion":(lib.attach_motion,"Map a local Cubism motion3.json to a shared action such as walk, sit, or wave.",""),
    "publish_character":(lib.publish,"Publish the selected draft as an offline role package.",""),
    "gallery":(gallery,"Refresh the offline image gallery and return its local path.",""),
}

def schema(fn,array):
    params=inspect.signature(fn).parameters
    props={}
    for key in params:
        props[key]=dict(type="array",items=dict(type="string")) if key==array else dict(type="integer" if key=="servant" else "string")
    return dict(type="object",properties=props,required=[k for k,v in params.items() if v.default is inspect.Parameter.empty],additionalProperties=False)

def dispatch(method,args):
    if method=="initialize":
        version=args.get("protocolVersion")
        return dict(protocolVersion=version if version in ("2025-03-26","2025-06-18","2025-11-25","2024-11-05") else "2025-11-25",capabilities={"tools":{}},serverInfo={"name":"prisma-pet-studio","version":"1.0.0"})
    if method=="ping":return {}
    if method=="tools/list":
        return dict(tools=[dict(name=name,description=desc,inputSchema=schema(fn,array)) for name,(fn,desc,array) in TOOLS.items()])
    if method=="tools/call":
        item=TOOLS.get(args["name"])
        if not item:raise KeyError(args["name"])
        import contextlib
        try:
            with contextlib.redirect_stdout(sys.stderr):
                result=item[0](**args.get("arguments",{}))
            return dict(content=[dict(type="text",text=json.dumps(result,ensure_ascii=False))])
        except Exception as e:return dict(isError=True,content=[dict(type="text",text=str(e))])
    raise KeyError(method)

def main():
    sys.stdin.reconfigure(encoding="utf8")
    sys.stdout.reconfigure(encoding="utf8")
    for line in sys.stdin:
        request={}
        try:
            request=json.loads(line)
            if "id" not in request:continue
            reply={"result":dispatch(request["method"],request.get("params",{}))}
        except KeyError as e:reply={"error":{"code":-32601,"message":str(e)}}
        except Exception as e:reply={"error":{"code":-32602,"message":str(e)}}
        print(json.dumps(dict(reply,jsonrpc="2.0",id=request.get("id")),ensure_ascii=False),flush=True)

if __name__=="__main__":main()

