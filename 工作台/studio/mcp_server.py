"""Local stdio MCP adapter for the desktop studio."""
import inspect
import json
from pathlib import Path
import sys
import library as lib
import providers as api
import online
import pipeline
import motion_designer
import planner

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

def create_product(name):
    return str(lib.create_product(name))

def switch_product(name):
    return lib.switch_product(name)

def extract_portrait(role, image):
    return lib.extract_portrait(role, image)

def auto_rig(role, image=""):
    return lib.auto_rig(role, image=image)

def verify_product(role="", product=""):
    return lib.verify_product(role=role, product=product)

def workflow_capabilities(tier="free"):
    return pipeline.tier_capabilities(tier)

def generate_pet_workflow(product, role, name, work="", persona="", tier="free", image_path="", voice_ref="", voice_ref_text="", prompt=""):
    return pipeline.run_workflow(
        product=product, role=role, name=name, work=work, persona=persona,
        tier=tier, image_path=image_path, voice_ref=voice_ref,
        voice_ref_text=voice_ref_text, prompt=prompt,
    )

def design_motion(keyword, seconds="", motion_id="", tier="free"):
    sec = float(seconds) if str(seconds).strip() else None
    res = motion_designer.design_motion(keyword, seconds=sec, motion_id=motion_id, tier=tier)
    saved = motion_designer.save_motion(res["motion"])
    return dict(provider=res["provider"], **saved)

def delete_motion(motion_id):
    return motion_designer.delete_motion(motion_id)

def research_character(name, work="", persona="", tier="free"):
    return planner.research_character(name, work=work, persona=persona, tier=tier)

def rate_voice(role, line_id, rating, review_note="", tone_note="", emotion=""):
    return lib.rate_voice(role, line_id, int(rating), review_note=review_note, tone_note=tone_note, emotion=emotion)

def gallery():
    return lib.gallery()

TOOLS={
    "online_status":(online.status,"Check optional online text model status locally. No credentials returned.",""),
    "online_text":(online.request_text,"Send explicitly supplied text to the configured external service if enabled. Task selects dialogue, emotion or translation model.",""),
    "workflow_capabilities":(workflow_capabilities,"Inspect available local (free) vs online API (paid) routing for the one-click desktop pet workflow.",""),
    "create_product":(create_product,"Create a new isolated desktop pet product directory with its own runtime exe.",""),
    "switch_product":(switch_product,"Switch the active product workspace dynamically.",""),
    "extract_portrait":(extract_portrait,"Remove background from a library image offline using U2-NetP and save a transparent portrait.",""),
    "auto_rig":(auto_rig,"Automatically estimate face/arm landmarks and generate a Live2D moc3 draft for a character.",""),
    "verify_product":(verify_product,"Run offline self-test and optional model-test on a built product executable.",""),
    "generate_pet_workflow":(generate_pet_workflow,"Run the resumable end-to-end one-click desktop pet workflow (free local-first or paid API tier).",""),
    "design_motion":(design_motion,"Generate a smooth continuous keyframe motion from a keyword and save it to 场景/motions.json (max 10 custom special motions).",""),
    "delete_motion":(delete_motion,"Delete a user-designed custom special motion from 场景/motions.json to free a slot.",""),
    "research_character":(research_character,"Research whether a character exists (VIP tier) and draft an editable persona/dialogue/action blueprint.",""),
    "rate_voice":(rate_voice,"Rate a generated voice line (1-5 stars) and attach tone/emotion feedback.",""),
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

