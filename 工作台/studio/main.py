"""Windows desktop authoring interface for the shared library and providers."""
import json
import base64
from pathlib import Path
import os
import sys
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import library as lib
import providers as api
import online
import motion_editor

class Studio:
    def __init__(self, root):
        self.root=root
        root.title("自定义桌宠工作台 · "+lib.BASE.name)
        root.geometry("950x780")
        published=lib.read(lib.PACKS/"active.json")
        roles=list(published)
        for path in sorted(lib.DRAFTS.glob("*.json")):
            data=lib.read(path)
            if path.stem not in roles and isinstance(data,dict) and data.get("id")==path.stem:
                roles.append(path.stem)
        self.role=tk.StringVar(value=next(iter(roles),"pet"))
        self.name=tk.StringVar()
        self.work=tk.StringVar()
        self.sources=tk.StringVar()
        self.reference=tk.StringVar()
        self.japanese=tk.StringVar()
        self.subtitle=tk.StringVar()
        self.scene=tk.StringVar(value="custom")
        self.backend=tk.StringVar(value="qwen-local")
        self.status=tk.StringVar(value="请选择图片或制作操作")
        self.filter=tk.StringVar()
        self.busy=False
        panel=ttk.Frame(root,padding=16)
        panel.pack(fill="both",expand=True)
        products=ttk.Frame(panel)
        products.pack(fill="x",pady=(0,10))
        ttk.Button(products,text="在线模型",command=lambda:self.guard(self.online_settings)).pack(side="right")
        ttk.Label(products,text="产品").pack(side="left")
        choices=[p.name for p in lib.PRODUCTS.iterdir() if (p/"角色包/active.json").is_file()]
        product=ttk.Combobox(products,values=choices,state="readonly",width=22)
        product.set(lib.BASE.name)
        product.pack(side="left",padx=8)
        product.bind("<<ComboboxSelected>>",lambda _:self.open_product(product.get()))
        ttk.Button(products,text="新建产品",command=lambda:self.guard(self.new_product)).pack(side="left")
        ttk.Button(products,text="打开产品目录",command=lambda:os.startfile(lib.BASE)).pack(side="left",padx=8)
        ttk.Button(products,text="本地模型目录",command=lambda:os.startfile(lib.MODELS)).pack(side="right")
        head=ttk.Frame(panel);head.pack(fill="x")
        for label,var,width in [("角色 ID",self.role,14),("名称",self.name,14),("作品",self.work,28)]:
            ttk.Label(head,text=label).pack(side="left")
            if var is self.role:
                self.selector=ttk.Combobox(head,textvariable=var,values=roles,width=width)
                self.selector.pack(side="left",padx=(4,12))
                self.selector.bind("<<ComboboxSelected>>",lambda _:self.guard(self.load))
            else:
                ttk.Entry(head,textvariable=var,width=width).pack(side="left",padx=(4,12))
        ttk.Button(head,text="载入",command=lambda:self.guard(self.load)).pack(side="left")
        ttk.Button(head,text="保存资料",command=lambda:self.run(lambda:lib.update(self.role.get(),name=self.name.get(),work=self.work.get()))).pack(side="left")
        tabs=ttk.Notebook(panel);tabs.pack(fill="both",expand=True,pady=12)
        image=ttk.Frame(tabs,padding=10);voice=ttk.Frame(tabs,padding=10);model=ttk.Frame(tabs,padding=10)
        tabs.add(image,text="搜索与选图");tabs.add(voice,text="日语台词");tabs.add(model,text="Live2D 与发布")
        ttk.Entry(image,textvariable=self.sources).pack(fill="x")
        self.buttons(image,("搜索来源",self.discover),("采集链接中的图片",self.collect),("批量导入图片",self.upload),("离线图库",lambda:os.startfile(lib.gallery())))
        ttk.Entry(image,textvariable=self.filter).pack(fill="x",pady=5)
        self.filter.trace_add("write",lambda *_:self.refresh())
        self.images=tk.Listbox(image,exportselection=False,height=12)
        self.images.pack(fill="both",expand=True)
        self.buttons(image,("查看选中图",lambda:os.startfile(lib.inside(lib.ROOT,self.selected()))),("设为桌宠立绘",self.select),("ComfyUI 工作流",self.chibi),("继续取回 Q 版",lambda:self.run(lambda:api.finish_chibi(self.role.get()),self.refresh)))
        self.buttons(image,("从图片提取角色",self.cutout),("本地文生图",lambda:self.draw(False)),("本地图生图",lambda:self.draw(True)))
        for label,var in [("参考音频或待导入音频",self.reference),("中文字幕",self.subtitle),("日语台词",self.japanese)]:
            ttk.Label(voice,text=label).pack(anchor="w")
            ttk.Entry(voice,textvariable=var).pack(fill="x",pady=(0,6))
        bar=ttk.Frame(voice);bar.pack(fill="x")
        ttk.Combobox(bar,textvariable=self.scene,values=lib.SCENES,state="readonly",width=17).pack(side="left")
        ttk.Combobox(bar,textvariable=self.backend,values=["qwen-local","gpt-sovits","gsv-local"],state="readonly",width=15).pack(side="left",padx=8)
        self.buttons(voice,("选音频文件",self.pick_audio),("采集 FGO 原声",self.capture),("中文生成日语稿",self.translate),("导入日语音频",self.upload_voice),("合成日语",self.synth))
        self.voices=tk.Listbox(voice,height=9,exportselection=False);self.voices.pack(fill="both",expand=True,pady=9)
        self.buttons(voice,("试听选中台词",self.preview),("设为参考音色",self.use_reference),("本地识别日语",self.recognize))
        self.current=ttk.Label(model);self.current.pack(anchor="w",pady=10)
        self.motion=tk.StringVar(value="wave")
        line=ttk.Frame(model);line.pack(fill="x",pady=8)
        ttk.Label(line,text="Cubism 动作槽").pack(side="left")
        action_ids=[m["id"] for m in lib.read(lib.STUDIO/"motions.json")]
        ttk.Combobox(line,textvariable=self.motion,values=action_ids,state="readonly",width=14).pack(side="left",padx=8)
        ttk.Button(line,text="导入动作文件",command=lambda:self.guard(self.import_motion)).pack(side="left")
        ttk.Button(line,text="编辑动作曲线",command=lambda:self.guard(lambda:motion_editor.curves(self))).pack(side="left",padx=8)
        ttk.Button(line,text="标定行走关节",command=lambda:self.guard(lambda:motion_editor.joints(self))).pack(side="left")
        ttk.Button(line,text="正面自动绑定",command=lambda:self.guard(lambda:motion_editor.front(self))).pack(side="left",padx=8)
        self.buttons(model,("导入 Cubism 模型",self.import_model),("用面部选区制作模型",self.rig),("发布角色包",lambda:self.run(lambda:lib.publish(self.role.get()),self.refresh)),("启动桌宠",self.launch))
        ttk.Label(panel,textvariable=self.status,wraplength=850).pack(fill="x")
        self.load()

    def online_settings(self):
        cfg=online.settings()
        form=tk.Toplevel(self.root)
        form.title("在线模型 · 兼容 Chat Completions")
        form.transient(self.root)
        enabled=tk.BooleanVar(value=cfg.get("enabled") is True)
        ttk.Checkbutton(form,text="启用工作台在线文本接口（所有产品共享）",variable=enabled).grid(row=0,columnspan=2,pady=10)
        fields=[]
        for i,(key,title) in enumerate([("endpoint","完整 HTTPS 地址"),("model","模型名"),("api_key","API Key")],1):
            ttk.Label(form,text=title).grid(row=i,column=0,padx=10)
            field=ttk.Entry(form,width=54,show="*" if key=="api_key" else "")
            field.insert(0,cfg.get(key,""))
            field.grid(row=i,column=1,padx=12,pady=5)
            fields.append(field)
        ttk.Label(form,text="建议用环境变量 PET_ONLINE_API_KEY，优先于输入框。\n输入的密钥保存在本地明文配置中。保存不会联网。\n测试仅向已保存的地址发送一句“请回复 OK”。").grid(row=4,columnspan=2,pady=10)
        def save():
            online.save(enabled.get(),*(f.get().strip() for f in fields))
            self.status.set("在线模型配置已保存")
            if form.winfo_exists():form.destroy()
        def test():
            self.run(lambda:online.request_text("请回复 OK"),lambda:messagebox.showinfo("在线模型","文本接口返回有效响应"))
        ttk.Button(form,text="保存",command=lambda:self.guard(save)).grid(row=5,column=0,pady=12)
        ttk.Button(form,text="测试已保存配置",command=test).grid(row=5,column=1,pady=12)

    def launch(self):
        if not lib.read(lib.PACKS/"active.json"):
            raise ValueError("请先发布至少一位角色")
        os.startfile(lib.BASE/"桌宠.exe")

    def new_product(self):
        name=simpledialog.askstring("新建产品","产品名称")
        if name:
            self.open_product(lib.create_product(name.strip()).name)

    def open_product(self,name):
        if name==lib.BASE.name:return
        subprocess.Popen([sys.executable,str(lib.STUDIO/"main.py")],
                         env=dict(os.environ,PET_PRODUCT=name),creationflags=subprocess.CREATE_NO_WINDOW)
        if not self.busy:self.root.destroy()

    def recognize(self):
        source=self.reference.get()
        result=[]
        self.run(lambda:result.append(api.recognize(source)),lambda:self.japanese.set(result[0]))

    def draw(self,reference):
        image=self.selected() if reference else ""
        role=self.role.get()
        prompt=simpledialog.askstring("本地生图","英文提示词",initialvalue="chibi character, full body, cute anime illustration, clean line art, plain white background")
        if prompt:
            self.run(lambda:api.local_picture(role,prompt,image),self.refresh)

    def buttons(self,parent,*items):
        bar=ttk.Frame(parent);bar.pack(fill="x",pady=9)
        for label,func in items:
            ttk.Button(bar,text=label,command=lambda f=func:self.guard(f)).pack(side="left",padx=(0,7))

    def guard(self,func):
        try:func()
        except Exception as e:messagebox.showerror("星光工房",str(e))

    def run(self,func,done=None):
        if self.busy:return
        self.busy=True
        self.status.set("正在处理…")
        def worker():
            try:result=func();error=None
            except Exception as e:result=None;error=str(e)
            self.root.after(0,lambda:self.complete(result,error,done))
        threading.Thread(target=worker,daemon=True).start()

    def complete(self,result,error,done):
        self.busy=False
        self.status.set(("失败 · "+error) if error else "完成")
        if error:messagebox.showerror("星光工房",error)
        elif done:done()

    def load(self):
        d=lib.draft(self.role.get())
        if d["id"] not in self.selector["values"]:
            self.selector.configure(values=[*self.selector["values"],d["id"]])
        self.name.set(d["name"]);self.work.set(d["work"])
        selected=lib.ROOT/"日语原声/已选声线/声线.json"
        entry=lib.read(selected).get(d["id"]) if selected.exists() else None
        self.reference.set(str(selected.parent/entry["sample"]) if entry else "")
        preferred=api.preferred_gsv(d["id"])
        self.backend.set("gsv-local" if preferred else "qwen-local")
        if preferred:self.reference.set(str(preferred))
        self.refresh()

    def refresh(self):
        self.items=[r for r in lib.read(lib.INDEX) if self.filter.get().lower() in json.dumps(r,ensure_ascii=False).lower()]
        self.images.delete(0,tk.END)
        for r in self.items:self.images.insert(tk.END,Path(r["file"]).name)
        d=lib.draft(self.role.get())
        self.current.config(text="当前立绘  "+d["image"]+"\nLive2D 模型  "+d["model"])
        self.voices.delete(0,tk.END)
        self.lines=d["lines"]
        for l in self.lines:self.voices.insert(tk.END,l.get("origin","日语原声")+" · "+l["text"])

    def selected(self):
        sel=self.images.curselection()
        if not sel:raise ValueError("请选择一张图片")
        return self.items[sel[0]]["file"]

    def select(self):
        lib.update(self.role.get(),image=self.selected(),model="")
        self.refresh()

    def cutout(self):
        role=self.role.get()
        image=self.selected()
        path=lib.inside(lib.ROOT,image)
        preview=subprocess.check_output(
            ["ffmpeg","-v","error","-i",str(path),"-vf","scale=740:490:force_original_aspect_ratio=decrease",
             "-frames:v","1","-f","image2pipe","-c:v","png","-"]
        )
        window=tk.Toplevel(self.root)
        window.title("框选要提取的角色")
        window.transient(self.root)
        ttk.Label(window,text="框选后可自动抠图。背景复杂或人物重叠时，沿边缘依次点出轮廓。").pack(padx=12,pady=8)
        mode=tk.StringVar(value="box")
        options=ttk.Frame(window)
        options.pack()
        ttk.Radiobutton(options,text="框选自动抠图",variable=mode,value="box").pack(side="left")
        ttk.Radiobutton(options,text="手动描轮廓",variable=mode,value="outline").pack(side="left")
        photo=tk.PhotoImage(data=base64.b64encode(preview))
        width,height=photo.width(),photo.height()
        area=tk.Canvas(window,width=width,height=height,highlightthickness=0)
        area.pack(padx=12)
        area.preview=photo
        area.create_image(0,0,image=photo,anchor="nw")
        rectangle=area.create_rectangle(0,0,width-1,height-1,outline="#ff72b4",width=2)
        start=[0,0]
        selection=[0,0,1,1]
        outline=[]

        def clear_outline():
            outline.clear()
            area.delete("outline")

        ttk.Button(options,text="清除轮廓",command=clear_outline).pack(side="left")

        def begin(event):
            if mode.get()=="outline":
                outline.append((event.x/width,event.y/height))
                area.create_oval(event.x-2,event.y-2,event.x+2,event.y+2,fill="#ff72b4",outline="",tags="outline")
                if len(outline)>1:
                    x,y=outline[-2]
                    area.create_line(x*width,y*height,event.x,event.y,fill="#ff72b4",width=2,tags="outline")
                return
            start[:]=event.x,event.y

        def drag(event):
            if mode.get()!="box":return
            x0,x1=sorted((start[0],max(0,min(width,event.x))))
            y0,y1=sorted((start[1],max(0,min(height,event.y))))
            selection[:]=x0/width,y0/height,x1/width,y1/height
            area.coords(rectangle,x0,y0,x1,y1)

        def extract():
            polygon=list(outline) if mode.get()=="outline" else None
            if polygon is not None and len(polygon)<3:
                raise ValueError("请至少点击三个轮廓点")
            if polygon is None and (selection[2]-selection[0]<.02 or selection[3]-selection[1]<.02):
                raise ValueError("选区过小，请重新框选")
            box=list(selection)
            window.destroy()
            result=[]
            def done():
                self.filter.set(Path(result[0]).name)
                self.images.selection_set(0)
                self.status.set("已加入透明立绘。可查看原尺寸，或选为桌宠立绘。")
            self.run(lambda:result.append(lib.extract_portrait(role,image,None if polygon else box,polygon)),done)

        area.bind("<Button-1>",begin)
        area.bind("<B1-Motion>",drag)
        ttk.Button(window,text="提取透明立绘",command=lambda:self.guard(extract)).pack(pady=10)

    def upload(self):
        files=filedialog.askopenfilenames(filetypes=[("图片","*.png *.jpg *.jpeg *.webp *.bmp *.gif")])
        name=self.name.get()
        if files:self.run(lambda:[lib.import_picture(Path(f),[name]) for f in files],self.refresh)

    def discover(self):
        role=self.role.get()
        query=" ".join((self.name.get(),self.work.get(),"公式 キャラクター ビジュアル"))
        def done():
            d=lib.draft(role)
            self.sources.set(" ".join(d["sources"]))
            self.status.set("已记录 "+str(len(d["sources"]))+" 个网页，可在上方补充链接。")
        self.run(lambda:api.discover(role,query),done)

    def collect(self):
        role=self.role.get();urls=self.sources.get().split()
        def done():
            self.refresh()
            state=lib.draft(role)["lastCollection"]
            self.status.set("网页 %s · 已存 %s · 失败 %s"%(state["pages"],state["saved"],len(state["failed"])))
        self.run(lambda:api.collect(role,urls),done)

    def capture(self):
        number=simpledialog.askinteger("FGO 日语原声","输入 Atlas Academy 从者编号",initialvalue={"illya":136,"kuro":137,"miyu":236}.get(self.role.get(),0))
        if number:
            role=self.role.get()
            self.run(lambda:api.collect_audio(role,number),lambda:os.startfile(lib.ROOT/"待核对原声"/role/str(number)))

    def pick_audio(self):
        path=filedialog.askopenfilename(filetypes=[("音频","*.wav *.mp3 *.ogg *.flac *.m4a")])
        if path:self.reference.set(path)

    def voice_line(self):
        sel=self.voices.curselection()
        if not sel:raise ValueError("请选择一条日语台词")
        return lib.inside(lib.ROOT,self.lines[sel[0]]["audio"])

    def preview(self):
        import winsound
        winsound.PlaySound(str(self.voice_line()),winsound.SND_FILENAME|winsound.SND_ASYNC)

    def use_reference(self):
        self.reference.set(str(self.voice_line()))

    def upload_voice(self):
        args=(self.role.get(),self.reference.get(),self.subtitle.get(),self.scene.get(),self.japanese.get())
        self.run(lambda:lib.add_voice(*args),self.refresh)

    def synth(self):
        args=(self.role.get(),self.reference.get(),self.japanese.get(),self.subtitle.get(),self.scene.get())
        backend=self.backend.get()
        ref_text=simpledialog.askstring("参考录音","参考录音的日语原文") if backend=="gpt-sovits" else ""
        if ref_text is None:return
        self.run(lambda:api.synth(*args,backend=backend,ref_text=ref_text),self.refresh)

    def translate(self):
        source=self.subtitle.get();result=[]
        self.run(lambda:result.append(api.translate(source)),lambda:self.japanese.set(result[0]))

    def chibi(self):
        role=self.role.get();picture=self.selected()
        workflow=filedialog.askopenfilename(title="选择 ComfyUI API 工作流",filetypes=[("JSON","*.json")])
        if not workflow:return
        prompt=simpledialog.askstring("Q 版提示词","输入提示词",initialvalue="全身正视 Q 版，保留参考图的发色、眼色与服饰，透明背景")
        if prompt:self.run(lambda:api.chibi(role,picture,workflow,prompt),self.refresh)

    def import_model(self):
        role=self.role.get();model=filedialog.askopenfilename(filetypes=[("Cubism 模型","*.model3.json")])
        if model:
            lib.model_files(model);lib.update(role,model=model);self.refresh()

    def import_motion(self):
        path=filedialog.askopenfilename(filetypes=[("Cubism 动作","*.motion3.json")])
        if path:
            role=self.role.get()
            action=self.motion.get()
            self.run(lambda:lib.attach_motion(role,action,path),self.refresh)

    def rig(self):
        role=self.role.get();d=lib.draft(role)
        marks=filedialog.askopenfilename(title="选择面部选区 JSON",filetypes=[("JSON","*.json")])
        if not marks:return
        import uuid
        folder=lib.DRAFTS/(role+"-model-"+uuid.uuid4().hex[:8])
        def build():
            subprocess.run([str(lib.PYTHON),str(lib.STUDIO/"rig.py"),str(lib.inside(lib.ROOT,d["image"])),str(folder),json.dumps(lib.read(marks))],check=True)
            model=folder/"pet.model3.json";lib.model_files(model);lib.update(role,model=str(model))
        self.run(build,self.refresh)

def main():
    root=tk.Tk();Studio(root);root.mainloop()

if __name__=="__main__":main()

