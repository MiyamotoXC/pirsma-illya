"""Product-scoped keyframe and leg landmark editing."""
import copy
import json
import subprocess
import uuid
import tkinter as tk
from tkinter import ttk
import library as lib


def preview_action(app,action,items,rig=None):
    active=lib.read(lib.PACKS/"active.json")
    role=lib.role_id(app.role.get())
    if role not in active:raise ValueError("请先发布该角色")
    if action.startswith("pair"):
        others=[name for name in active if name!=role]
        if not others:raise ValueError("组合动作需要两个已发布角色")
        role="+".join(name for name in active if name in (role,others[0]))
    if app.busy:raise ValueError("请等待当前任务完成")
    temp=lib.BASE/"场景"
    token=uuid.uuid4().hex
    files={temp/(".preview-"+token+".json"):copy.deepcopy(items)}
    if rig is not None:
        validate_rig(rig)
        files[temp/(".preview-"+token+".rig.json")]=copy.deepcopy(rig)
    def run():
        try:
            for file,data in files.items():lib.write(file,data)
            subprocess.run([str(lib.BASE/"桌宠.exe"),"--preview-motion",role,action,token],
                           check=True,timeout=55)
        finally:
            for file in files:file.unlink(missing_ok=True)
    app.run(run)


def estimate(mode,path,role):
    raw=subprocess.check_output([str(lib.PYTHON),str(lib.STUDIO/"auto_landmarks.py"),mode,str(path),role],
                                creationflags=subprocess.CREATE_NO_WINDOW)
    result=json.loads(raw)
    if "error" in result:raise ValueError(result["error"])
    return result


def validate_rig(data):
    for side in ("side","angle"):
        for leg in ("far","near"):
            bone=data[side][leg]
            hip,knee,sole=(bone[key] for key in ("hip","knee","sole"))
            if not (hip[1]+12<=knee[1]<=sole[1]-12):
                raise ValueError("关节顺序应为髋、膝、鞋底，相邻高度至少相差 12 像素。")
            if any(not 0<=v<=768 for pt in (hip,knee,sole) for v in pt):
                raise ValueError("关节点超出画布。")


def joints(app):
    role=lib.role_id(app.role.get())
    directory=lib.BASE/"场景/走路"
    path=directory/(role+".rig.json")
    data=lib.read(path) if path.exists() else estimate("walk",directory,role)
    win=tk.Toplevel(app.root)
    win.title(role+" · 行走关节")
    view=tk.StringVar(win,value="side")
    leg=tk.StringVar(win,value="near")
    layer=tk.StringVar(win,value="joints")
    bar=ttk.Frame(win,padding=8)
    bar.pack(fill="x")
    board=tk.Canvas(win,width=512,height=512,bg="#e8e4ee",highlightthickness=0)
    board.pack()
    selected=None
    cache={}
    def bone():
        return data[view.get()][leg.get()]
    def boundary():
        if layer.get()=="mask":return bone(),"mask"
        return data[view.get()]["edges"],int(layer.get())
    def redraw():
        b=bone()
        frame=int(layer.get()) if layer.get() in ("0","1") else b["frame"]
        name=f"{role}-{view.get()}-{frame}.png"
        if name not in cache:
            photo=tk.PhotoImage(file=str(directory/name))
            cache[name]=photo.zoom(2).subsample(3)
        board.delete("all")
        board.create_image(0,0,image=cache[name],anchor="nw")
        if layer.get()!="joints":
            group,key=boundary()
            pts=[tuple(float(n)/1.5 for n in p.split(",")) for p in group[key].split()]
            board.create_line(*(pts+[pts[0]] if key=="mask" else pts),fill="#ae4430",width=2)
            for x,y in pts:board.create_oval(x-3,y-3,x+3,y+3,fill="white",outline="#ae4430")
            return
        board.create_polygon(*[float(v)/1.5 for v in b["mask"].replace(","," ").split()],
                             outline="#ce5940",fill="",dash=(3,3))
        coords=[(x/1.5,y/1.5) for x,y in (b[k] for k in ("hip","knee","sole"))]
        board.create_line(*coords,fill="#125b92",width=3)
        for (x,y),label in zip(coords,("髋","膝","鞋底")):
            board.create_oval(x-6,y-6,x+6,y+6,fill="#fff",outline="#125b92",width=2)
            board.create_text(x+12,y,text=label,anchor="w",fill="#183655")
    def down(event):
        nonlocal selected
        if layer.get()!="joints":
            group,key=boundary()
            pts=[tuple(float(n)/1.5 for n in p.split(",")) for p in group[key].split()]
            distances=[(x-event.x)**2+(y-event.y)**2 for x,y in pts]
            selected=distances.index(min(distances)) if min(distances)<100 else None
            return
        selected=next((k for k in ("hip","knee","sole") if
                       (bone()[k][0]/1.5-event.x)**2+(bone()[k][1]/1.5-event.y)**2<169),None)
    def move(event):
        if selected is not None:
            xy=[min(768,max(0,round(v*1.5))) for v in (event.x,event.y)]
            if layer.get()=="joints":bone()[selected]=xy
            else:
                group,key=boundary()
                pts=group[key].split()
                pts[selected]="%d,%d"%tuple(xy)
                group[key]=" ".join(pts)
            redraw()
    def infer():
        candidate=estimate("walk",directory,role)
        validate_rig(candidate)
        data.update(candidate)
        redraw()
    def save():
        validate_rig(data)
        if path.exists():lib.write(path.with_suffix(".previous.json"),lib.read(path))
        lib.write(path,data)
        app.status.set("已保存关节，重启桌宠生效")
        win.destroy()
    def demo():
        path=lib.BASE/"场景/motions.json"
        preview_action(app,"walk",lib.read(path if path.exists() else lib.STUDIO/"motions.json"),data)
    modes=ttk.Frame(win)
    modes.pack()
    for title,tag in (("关节","joints"),("腿部轮廓","mask"),("上身边界 A","0"),("上身边界 B","1")):
        ttk.Radiobutton(modes,text=title,variable=layer,value=tag,command=redraw).pack(side="left",padx=5)
    for label,var,val in (("侧走",view,"side"),("斜走",view,"angle"),("前景腿",leg,"near"),("后景腿",leg,"far")):
        ttk.Radiobutton(bar,text=label,variable=var,value=val,command=redraw).pack(side="left",padx=4)
    board.bind("<Button-1>",down)
    board.bind("<B1-Motion>",move)
    app.buttons(win,("自动标定两种走姿",infer),("预览走路",demo),("保存关节",save),("放弃修改",win.destroy))
    redraw()
    win.grab_set()


def front(app):
    """Review, adjust, then build to a new draft. Never change a published pack."""
    from pathlib import Path
    import uuid
    role=lib.role_id(app.role.get())
    draft=lib.draft(role)
    if not draft.get("image"):raise ValueError("请先选择透明单人全身立绘")
    image=lib.inside(lib.ROOT,draft["image"])
    old=Path(draft["model"]).with_name("landmarks.json") if draft.get("model") else None
    data=lib.read(old) if old and old.is_file() else estimate("front",image,role)
    win=tk.Toplevel(app.root)
    win.title(role+" · 正面骨骼")
    photo=tk.PhotoImage(file=str(image))
    factor=max(1,(max(photo.width(),photo.height())+579)//580)
    thumb=photo.subsample(factor)
    width,height=thumb.width(),thumb.height()
    board=tk.Canvas(win,width=width,height=height,bg="#e8e4ee",highlightthickness=0)
    board.image=thumb
    board.pack()
    handles=[]
    selection=None
    def dot(array,index):
        x,y=array[index]*width,array[index+1]*height
        handles.append((x,y,array,index))
        board.create_oval(x-4,y-4,x+4,y+4,outline="#134865",fill="white",width=2)
    def draw():
        board.delete("all")
        handles.clear()
        board.create_image(0,0,image=thumb,anchor="nw")
        for name in ("eyeL","eyeR","mouth"):
            box=data[name]
            board.create_rectangle(box[0]*width,box[1]*height,box[2]*width,box[3]*height,outline="#125b92")
            dot(box,0);dot(box,2)
        limbs=data.setdefault("limbs",{})
        for arm,sign in (("wave",-1),("right",1)):
            if not limbs.get(arm+"Arm"):continue
            coords=limbs[arm+"Arm"]
            board.create_polygon(*[(x*width,y*height) for x,y in coords],fill="",outline="#ad4934")
            for point in coords:dot(point,0)
            shoulder=limbs[arm+"Shoulder"]
            for name,dx,dy in (("Elbow",.067,.086),("Wrist",.142,.143)):
                limbs.setdefault(arm+name,[shoulder[0]+dx*sign,shoulder[1]+dy])
            joints=[limbs[arm+n] for n in ("Shoulder","Elbow","Wrist")]
            board.create_line(*[(x*width,y*height) for x,y in joints],fill="#15663a",width=3)
            for pt in joints:dot(pt,0)
        if limbs:
            board.create_line(0,height*limbs["hip"],width,height*limbs["hip"],fill="#125b92",dash=(4,4))
    def down(e):
        nonlocal selection
        selection=min(handles,key=lambda p:(p[0]-e.x)**2+(p[1]-e.y)**2)
        if (selection[0]-e.x)**2+(selection[1]-e.y)**2>100:selection=None
    def move(e):
        if selection:
            _,_,point,i=selection
            point[i:i+2]=[round(min(1,max(0,e.x/width)),5),round(min(1,max(0,e.y/height)),5)]
            draw()
    def infer():
        result=estimate("front",image,role)
        data.clear();data.update(result)
        draw()
    def save():
        for name in ("eyeL","eyeR","mouth"):
            x,y,r,b=data[name]
            if r-x<.006 or b-y<.005:raise ValueError("请检查眼睛和嘴巴的方框顺序及尺寸")
        folder=lib.DRAFTS/(role+"-model-"+uuid.uuid4().hex[:8])
        def build():
            subprocess.run([str(lib.PYTHON),str(lib.STUDIO/"rig.py"),str(image),str(folder),json.dumps(data)],
                           check=True,creationflags=subprocess.CREATE_NO_WINDOW)
            model=folder/"pet.model3.json"
            lib.model_files(model)
            if lib.draft(role)["image"]!=draft["image"]:raise ValueError("立绘已改变，请重新标定")
            lib.update(role,model=str(model))
        if app.busy:raise ValueError("请等当前任务完成")
        win.destroy()
        app.run(build,app.refresh)
    board.bind("<Button-1>",down)
    board.bind("<B1-Motion>",move)
    ttk.Label(win,text="拖动眼口框、手臂轮廓与肩肘腕。自动定位适用于正面 Q 版全身图。").pack()
    app.buttons(win,("自动定位",infer),("生成模型草稿",save),("取消",win.destroy))
    draw()
    win.grab_set()


def curves(app):
    path=lib.BASE/"场景/motions.json"
    defaults=lib.read(lib.STUDIO/"motions.json")
    items=lib.read(path) if path.exists() else copy.deepcopy(defaults)
    item=next(m for m in items if m["id"]==app.motion.get())
    original=next(m for m in defaults if m["id"]==item["id"])
    win=tk.Toplevel(app.root)
    win.title("动作曲线 · "+item["label"])
    names=list(item["tracks"])
    key=tk.StringVar(win,value=names[0])
    duration=tk.StringVar(win,value=str(item["seconds"]))
    bar=ttk.Frame(win,padding=10)
    bar.pack(fill="x")
    selector=ttk.Combobox(bar,state="readonly",values=names,textvariable=key,width=15)
    selector.pack(side="left")
    ttk.Label(bar,text="时长（秒）").pack(side="left",padx=8)
    ttk.Entry(bar,textvariable=duration,width=8).pack(side="left")
    board=tk.Canvas(win,width=600,height=300,bg="#f5f7fc",highlightthickness=0)
    board.pack()
    ttk.Label(win,text="拖动节点改变时间和幅度。折线表示关键帧，播放时使用平滑插值。").pack(pady=6)
    selected=None
    def redraw(*args):
        nonlocal low,high
        points=item["tracks"][key.get()]
        base=[y for x,y in original["tracks"][key.get()]]
        low,high=min(base),max(base)
        if high==low:high+=.01
        board.delete("all")
        coords=[(46+x*514,264-(y-low)*222/(high-low)) for x,y in points]
        if len(coords)>1:board.create_line(*coords,fill="#6376aa",width=2)
        for (x,y),(_,v) in zip(coords,points):
            board.create_oval(x-5,y-5,x+5,y+5,fill="#244791",outline="white")
            board.create_text(x,y-16,text=f"{v:.3g}")
    low,high=0,1
    def down(e):
        nonlocal selected
        selected=next((i for i,(x,y) in enumerate(item["tracks"][key.get()])
                       if (46+x*514-e.x)**2+(264-(y-low)*222/(high-low)-e.y)**2<144),None)
    def move(e):
        if selected is None:return
        points=item["tracks"][key.get()]
        if 0<selected<len(points)-1:
            points[selected][0]=round(max(points[selected-1][0]+.005,min(points[selected+1][0]-.005,(e.x-46)/514)),4)
        points[selected][1]=round(low+(high-low)*max(0,min(1,(264-e.y)/222)),4)
        redraw()
    def reset():
        item.update(copy.deepcopy(original))
        duration.set(str(item["seconds"]))
        redraw()
    def save(preview=False):
        seconds=float(duration.get())
        if not .3<=seconds<=30:raise ValueError("时长应为 0.3 到 30 秒")
        item["seconds"]=seconds
        if preview:
            preview_action(app,item["id"],items)
            return
        lib.write(path,items)
        app.status.set("已保存当前产品的动作，重启桌宠生效")
        win.destroy()
    selector.bind("<<ComboboxSelected>>",redraw)
    board.bind("<Button-1>",down)
    board.bind("<B1-Motion>",move)
    app.buttons(win,("预览未保存动作",lambda:save(True)),("保存动作",save),("恢复此动作默认值",reset),("放弃修改",win.destroy))
    redraw()
    win.grab_set()
