"""Emit premultiplied BGRA frames at the resolution requested by WPF."""
import os
import sys
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"]="1"
# Native SDKs can log to stdout. Keep the binary pipe separate even for native printf.
frames=os.fdopen(os.dup(sys.stdout.fileno()),"wb",buffering=0)
os.dup2(sys.stderr.fileno(),sys.stdout.fileno())
import json
import math
import time
from pathlib import Path
import pygame
from OpenGL.GL import glReadPixels,GL_BGRA,GL_UNSIGNED_BYTE,glViewport
import numpy as np
from PIL import Image
import live2d.v3 as cubism
from pose_mixer import PoseMixer

_DESK_MESH_CACHE = {}


def _get_desk_mesh(size, grid=24):
    mesh = _DESK_MESH_CACHE.get(size)
    if mesh is not None:
        return mesh
    scale = size / 896.0
    cx = 448.0 * scale
    y_piv = 322.0 * scale
    inv_w = 1.0 / max(1e-3, 20.0 * scale)
    dy_h = 14.0 * scale
    dx_h = 1.5 * scale

    def inv_pt(dx, dy):
        sx, sy = float(dx), float(dy)
        for _ in range(6):
            wh = 0.5 * (1.0 - math.tanh((sy - y_piv) * inv_w))
            fy = sy + dy_h * wh + (1.0 - wh) * (-0.17 * max(0.0, sy - y_piv))
            sy += (dy - fy)
            px = 0.94 - 0.08 * min(1.0, max(0.0, sy / size))
            tw = 1.0 + 0.02 * (1.0 - wh)
            fx = cx + (sx - cx) * px * tw + dx_h * wh
            sx += (dx - fx)
        return (sx, sy)

    xs = [int(round(i * size / grid)) for i in range(grid + 1)]
    ys = [int(round(j * size / grid)) for j in range(grid + 1)]
    mesh = []
    for j in range(grid):
        for i in range(grid):
            x0, x1 = xs[i], xs[i + 1]
            y0, y1 = ys[j], ys[j + 1]
            p00 = inv_pt(x0, y0)
            p01 = inv_pt(x0, y1)
            p11 = inv_pt(x1, y1)
            p10 = inv_pt(x1, y0)
            mesh.append(((x0, y0, x1, y1), (*p00, *p01, *p11, *p10)))
    _DESK_MESH_CACHE[size] = mesh
    return mesh

motion_file=Path(sys.argv[2]) if len(sys.argv)>2 and sys.argv[2] else Path(__file__).with_name("motions.json")
MOTIONS = {entry["id"]: entry for entry in json.loads(motion_file.read_text("utf-8-sig"))}
# 叠加当前子产物的自定义特殊动作（通用底座由 motion_file 提供）
product_motions = Path.cwd() / "场景" / "motions.json"
if product_motions.is_file() and product_motions.resolve() != motion_file.resolve():
    try:
        for entry in json.loads(product_motions.read_text("utf-8-sig")):
            if isinstance(entry, dict) and entry.get("id"):
                MOTIONS[entry["id"]] = entry
    except Exception:
        pass
spells = Path.cwd() / "场景" / "spell_motions.json"
if spells.is_file():
    MOTIONS.update({entry["id"]:entry for entry in json.loads(spells.read_text("utf8")) if entry["id"].startswith("magic_")})
CHANNELS = {
    "yaw": "ParamAngleX", "pitch": "ParamAngleY", "roll": "ParamAngleZ",
    "body": "ParamBodyAngleZ", "wave": "ParamPetWave",
    "stride": "ParamPetStride", "sit": "ParamPetSit", "nod": "ParamPetNod", "bow":"ParamPetBow", "armRight":"ParamPetArmRight",
}
POSE_PARAMS = frozenset(CHANNELS.values())


def tangent(points, i):
    if i == 0 or i == len(points)-1:
        return 0.
    x,y=points[i]
    left=(y-points[i-1][1])/(x-points[i-1][0])
    right=(points[i+1][1]-y)/(points[i+1][0]-x)
    return 0. if left*right<=0 else 2*left*right/(left+right)


def sample(points, progress):
    for i, ((start, a), (end, b)) in enumerate(zip(points, points[1:])):
        if progress <= end:
            amount = max(0, (progress - start) / (end - start))
            slope=(1-amount)*tangent(points,i)-amount*tangent(points,i+1)
            return a + (b-a)*amount**2*(3-2*amount) + (end-start)*amount*(1-amount)*slope
    return points[-1][1]


def main(path):
    size=256
    pygame.display.init()
    pygame.display.gl_set_attribute(pygame.GL_ALPHA_SIZE,8)
    pygame.display.set_mode((896,896),pygame.OPENGL|pygame.DOUBLEBUF|pygame.HIDDEN)
    cubism.init();cubism.glInit()
    resolved_model_path = Path(path).resolve()
    model=cubism.LAppModel();model.LoadModelJson(str(resolved_model_path));model.Resize(size,size)
    desk_json_path = resolved_model_path.with_name("pet.desk.model3.json")
    desk_model = None
    if desk_json_path.is_file():
        desk_model = cubism.LAppModel()
        desk_model.LoadModelJson(str(desk_json_path))
        desk_model.Resize(size, size)
    motion_groups=json.loads(resolved_model_path.read_text("utf-8-sig"))["FileReferences"].get("Motions",{})
    parameters={model.GetParameter(i).id for i in range(model.GetParameterCount())}
    part_ids=list(model.GetPartIds()) if hasattr(model,"GetPartIds") else []
    arm_part_indices=[i for i,pid in enumerate(part_ids) if pid in ("arm","armRight")]
    native={key.casefold():key for key in motion_groups if motion_groups[key]}
    previous_sequence=None
    mixer=PoseMixer()
    start=time.monotonic()
    for request in sys.stdin:
        fields=request.split()
        x,y,mouth,touch=map(float,fields[:4])
        action, progress, sequence=fields[4:7] or ("idle","0","0")
        requested=int(fields[7]) if len(fields)>7 else 256
        expression=fields[8] if len(fields)>8 else "neutral"
        if not 256<=requested<=896:
            raise ValueError("Frame resolution outside the supported range")
        if requested!=size:
            size=requested
            model.Resize(size,size)
            if desk_model is not None:
                desk_model.Resize(size,size)
        progress=float(progress)
        group=native.get(action)
        changed=sequence!=previous_sequence
        if group and changed:
            model.StartRandomMotion(group)
        elif changed and previous_sequence is not None:
            model.StopAllMotions()
        previous_sequence=sequence
        pygame.event.pump();model.Update()
        if desk_model is not None:
            desk_model.Update()
        t=time.monotonic()-start
        if touch and motion_groups:
            group=next((g for g in motion_groups if "tap" in g.lower()),None)
            if group:model.StartRandomMotion(group)
        blink=min(1,abs(t%4.2-2.1)/.145)
        blink=blink*blink*(3-2*blink)
        if group:
            values={"ParamMouthOpenY":mouth} if mouth>0 else {}
            mixer.reset()
            desk_mode = False
        else:
            values={"ParamAngleX":x*18,"ParamAngleY":y*12,"ParamAngleZ":0,"ParamEyeBallX":x,"ParamEyeBallY":y,
                    "ParamEyeLOpen":blink,"ParamEyeROpen":blink,"ParamBreath":.5+.5*math.sin(t*2),
                    "ParamMouthOpenY":mouth,"ParamBodyAngleZ":8*touch,
                    "ParamPetWave":0,"ParamPetArmRight":0,"ParamPetStride":0,"ParamPetSit":0,"ParamPetNod":0,"ParamPetBow":0}
            tracks=MOTIONS.get(action, {}).get("tracks",{})
            if action=="nod":
                values.update(ParamEyeLOpen=1,ParamEyeROpen=1)
            for channel, curve in tracks.items():
                if action=="bow" and channel in ("pitch","nod") and "ParamPetBow" in parameters:
                    values["ParamAngleY"]=0
                    continue
                if channel=="pitch" and "nod" in tracks and "ParamPetNod" in parameters:
                    values["ParamAngleY"]=0
                    continue
                value=sample(curve,progress)
                if channel in CHANNELS:values[CHANNELS[channel]]=value
                if channel=="eye":values.update(ParamEyeLOpen=value,ParamEyeROpen=value)
                if channel=="mouth":values["ParamMouthOpenY"]=max(mouth,value)
            if action=="read" and "ParamPetCape" in parameters:
                hold=max(0.,min(1.,progress/.18,(1-progress)/.15))
                hold=hold*hold*(3-2*hold)
                turn=max(0.,1-abs(progress-.56)/.075)
                values["ParamPetWave"]=-hold*(1-.26*turn)
                values["ParamPetArmRight"]=-hold
            mixer.apply(values,t,changed,expression,action,mouth,POSE_PARAMS)
            if len(fields)>=12:
                hair,hem,lift=map(float,fields[9:12])
                values["ParamHairSide"]=max(-1,min(1,hair+.38*values["ParamHairSide"]))
                values["ParamPetCape"]=max(-1,min(1,hem+.24*lift+.36*values["ParamPetCape"]))
                values["ParamPetSkirt"]=max(-1,min(1,.7*hem+.3*lift))
            # 键鼠同步融合模式：切换净空副模型或隐藏原站姿双臂，并注入俯身前倾低头基准姿态与节奏反馈
            desk_mode = len(fields) >= 17 and fields[16] == "1"
            s_left = s_right = s_nod = s_tilt = 0.0
            if len(fields) >= 16:
                s_left, s_right, s_nod, s_tilt = map(float, fields[12:16])
            if desk_mode:
                values["ParamPetWave"] = 0.0
                values["ParamPetArmRight"] = 0.0
                values["ParamPetNod"] = 0.95
                values["ParamPetBow"] = 0.22
                values["ParamAngleX"] = max(-28.0, min(28.0, 13.0 + x * 9.0))
                values["ParamAngleY"] = max(-30.0, min(18.0, -18.0 + y * 7.0 - s_nod * 6.5))
                values["ParamAngleZ"] = max(-22.0, min(22.0, values.get("ParamAngleZ", 0.0) + s_tilt * 5.5))
                values["ParamBodyAngleZ"] = max(-15.0, min(15.0, 5.0 + s_tilt * 3.0))
                values["ParamEyeBallX"] = max(-1.0, min(1.0, x * 0.75))
                values["ParamEyeBallY"] = max(-1.0, min(1.0, 0.28 + y * 0.45))
            else:
                if hasattr(model, "SetPartOpacity"):
                    for idx in arm_part_indices:
                        model.SetPartOpacity(idx, 1.0)
                if len(fields) >= 16 and action == "idle":
                    if s_left > 0.01:
                        values["ParamPetWave"] = max(values.get("ParamPetWave", 0.0), min(1.0, s_left * 0.72))
                    if s_right > 0.01:
                        values["ParamPetArmRight"] = max(values.get("ParamPetArmRight", 0.0), min(1.0, s_right * 0.72))
                    if s_nod > 0.01:
                        values["ParamAngleY"] = max(-30.0, min(30.0, values.get("ParamAngleY", 0.0) - s_nod * 7.5))
                    if abs(s_tilt) > 0.01:
                        values["ParamAngleZ"] = max(-25.0, min(25.0, values.get("ParamAngleZ", 0.0) + s_tilt * 6.5))
                        values["ParamBodyAngleZ"] = max(-15.0, min(15.0, values.get("ParamBodyAngleZ", 0.0) + s_tilt * 3.5))
        active_model = desk_model if (desk_mode and desk_model is not None) else model
        if desk_mode and desk_model is None and hasattr(active_model, "SetPartOpacity"):
            for idx in arm_part_indices:
                active_model.SetPartOpacity(idx, 0.0)
        for key,value in values.items():
            if key in parameters:active_model.SetParameterValue(key,value)
        glViewport(0,0,size,size);cubism.clearBuffer();active_model.Draw()
        frame=glReadPixels(0,0,size,size,GL_BGRA,GL_UNSIGNED_BYTE)
        rows=np.frombuffer(frame,np.uint8).reshape(size,size*4)
        upright=np.ascontiguousarray(rows[::-1])
        if desk_mode and desk_model is not None:
            im = Image.frombuffer("RGBA", (size, size), upright, "raw", "RGBA", 0, 1)
            warped = im.transform((size, size), Image.Transform.MESH, _get_desk_mesh(size), Image.Resampling.BICUBIC)
            frames.write(warped.tobytes())
        else:
            frames.write(upright)
    if desk_model is not None:
        del desk_model
    del model
    cubism.glRelease();cubism.dispose();pygame.display.quit()
if __name__=="__main__":main(sys.argv[1])

