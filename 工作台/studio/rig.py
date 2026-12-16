"""Build an editable landmark rig and a real Cubism model from a transparent portrait."""
import json
from pathlib import Path
import sys
import math
from itertools import product
from PIL import Image, ImageDraw, ImageFilter, ImageChops
import numpy as np

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE.parent/".runtime/autorig/src"))
from autorig.build import RigBuilder, ArtMeshSpec
from autorig.mesh import Mesh

# Bounds in normalized image coordinates, editable for each illustration.
ILLYA={"eyeL":[.389,.178,.482,.238],"eyeR":[.522,.176,.610,.235],"mouth":[.475,.247,.528,.266],
       "pivot":[.50,.276]}


def arm_ik(elbow, wrist, goal, side):
    """Local two-bone solve with the elbow outside the book, in pixel space."""
    ex,ey=elbow
    fx,fy=wrist[0]-ex,wrist[1]-ey
    a,b=math.hypot(ex,ey),math.hypot(fx,fy)
    if min(a,b)<1:raise ValueError("肩肘腕关节不能重合")
    gx,gy=goal
    dist=min(a+b,max(abs(a-b)+.01,math.hypot(gx,gy)))
    angle=side*math.acos(min(1,max(-1,(dist*dist-a*a-b*b)/(2*a*b))))
    base=math.atan2(gy,gx)-math.atan2(b*math.sin(angle),a+b*math.cos(angle))
    root=base-math.atan2(ey,ex)
    joint=angle+math.atan2(ey,ex)-math.atan2(fy,fx)
    return root,joint

def tapered_line(image, points, width, color):
    zoom=4
    ink=Image.new("L",(image.width*zoom,image.height*zoom))
    draw=ImageDraw.Draw(ink)
    for i, (start, end) in enumerate(zip(points,points[1:])):
        t=(i+.5)/(len(points)-1)
        thickness=max(1,round(width*zoom*(.25+.75*np.sin(np.pi*t)**.65)))
        draw.line([(u*zoom,v*zoom) for u,v in (start,end)],fill=255,width=thickness)
    stroke=Image.new("RGBA",image.size,color)
    stroke.putalpha(ink.resize(image.size,Image.Resampling.LANCZOS))
    image.alpha_composite(stroke)


def match_hair_edge(base, bounds, pixels, edge, left):
    x,y,r,b=bounds
    trace,lash_y=edge
    w,h=base.size
    rows=np.arange(y,b)
    columns=np.arange(x,r)
    ys,xs=np.array(trace).T
    edge_x=np.interp(rows/h,ys,xs)*w
    distance=columns[None,:]-edge_x[:,None]
    if not left:
        distance=-distance
    face=np.clip((distance+.35)/1.8,0,1)
    distance_y=np.abs(rows/h-lash_y)
    hair=np.clip((.0105-distance_y)/.0045,0,1)[:,None]*(1-face)
    original=np.asarray(base)
    top=original[round((lash_y-.012)*h),x:r,:3]
    bottom=original[round((lash_y+.012)*h),x:r,:3]
    weight=np.clip((rows/h-lash_y+.012)/.024,0,1)[:,None,None]
    repaired=top*(1-weight)+bottom*weight
    coverage=face+hair
    pixels[:,:,:3]=((pixels[:,:,:3]*face[:,:,None]+repaired*hair[:,:,None])
                    /np.maximum(coverage[:,:,None],1e-6)).round().astype(np.uint8)
    pixels[:,:,3]=(pixels[:,:,3]*coverage).round().astype(np.uint8)


def build(source,folder,marks):
    source=Path(source);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    base=Image.open(source).convert("RGBA");base.thumbnail((850,1024))
    w,h=base.size
    if base.getextrema()[3][0]==255:raise ValueError("请先选用有透明背景的角色全身图")
    layers=[]
    for name in ("eyeL","eyeR","mouth"):
        coords=marks[name]
        if len(coords)!=4 or not (0<=coords[0]<coords[2]<=1 and 0<=coords[1]<coords[3]<=1):raise ValueError("面部选区无效")
        x,y,r,b=[round(v*scale) for v,scale in zip(coords,(w,h,w,h))]
        if name.startswith("eye"):
            x=max(0,x-round(w*.014));r=min(w,r+round(w*.014))
            y=max(0,y-round(h*.004));b=min(h,b+round(h*.006))
            size=(r-x,b-y)
            stencil=Image.new("L",size)
            pen=ImageDraw.Draw(stencil)
            # Tight coverage across the lashes and iris, below the original brow.
            outline=[(.02,.47),(.07,.32),(.18,.11),(.32,.015),(.64,.015),(.83,.10),
                     (.99,.46),(.88,.72),(.74,.88),(.60,.97),(.38,.97),(.22,.86),(.10,.70)]
            pen.polygon([(int(u*(size[0]-1)),int(v*(size[1]-1))) for u,v in outline],fill=255)
            stencil=stencil.filter(ImageFilter.GaussianBlur(1.25))
            rgb=np.array([base.getpixel((round(w*u),round(h*v)))[:3]
                          for u,v in ((.49,.235),(.48,.225),(.49,.245),(.52,.245))])
            skin=np.median(rgb,axis=0)
            pixels=np.empty((size[1],size[0],4),dtype=np.uint8)
            tone=np.linspace(-7,0,size[1])[:,None,None]
            pixels[:,:,:3]=np.clip(skin[None,None,:]+tone,0,255).astype(np.uint8)
            pixels[:,:,3]=np.asarray(stencil)
            left=name=="eyeL"
            edge=marks.get("faceEdges",{}).get(name)
            if edge:
                match_hair_edge(base,(x,y,r,b),pixels,edge,left)
            lid=Image.fromarray(pixels)
            # Match the resting lash line to the tilt of each eye.
            path=[((.17+.64*t)*size[0],
                   (.53+.083*np.sin(np.pi*t)+.072*(t if left else 1-t))*size[1])
                  for t in np.linspace(0,1,41)]
            tapered_line(lid,path,.063*size[1],(65,41,48))
            brow=marks.get("brows",{}).get(name)
            if brow:
                points,color=brow
                # Reinforce only the brow segment visible between strands of fringe.
                top=min(y,round(min(v for u,v in points)*h)-4)
                brow_lid=Image.new("RGBA",(r-x,b-top))
                brow_lid.alpha_composite(lid,(0,y-top))
                start,arch,end=np.array(points)
                path=[(1-t)**2*start+2*t*(1-t)*arch+t*t*end for t in np.linspace(0,1,28)]
                tapered_line(brow_lid,[(u*w-x,v*h-top) for u,v in path],.0028*h,tuple(color))
                lid,y=brow_lid,top
            layers.append(("lid"+name[-1],lid,(x,y,r,b)))
            continue
        face=base.crop((x,y,r,b)); mask=Image.new("L",face.size);draw=ImageDraw.Draw(mask)
        draw.ellipse((0,0,r-x-1,b-y-1),fill=255);mask=mask.filter(ImageFilter.GaussianBlur(.65))
        face.putalpha(ImageChops.multiply(face.getchannel("A"),mask))
        skin=base.getpixel(((x+r)//2,min(h-1,b+3)))
        base.paste(skin,(x,y,r,b),mask)
        layers.append((name,face,(x,y,r,b)))
    layers.insert(0,("body",base,(0,0,w,h)))
    limbs=marks.get("limbs",{})
    for layer,key in (("arm","waveArm"),("armRight","rightArm")):
        if not limbs.get(key):continue
        mask=Image.new("L",base.size)
        ImageDraw.Draw(mask).polygon([(round(x*w),round(y*h)) for x,y in limbs[key]],fill=255)
        bounds=mask.getbbox()
        arm=base.copy()
        arm.putalpha(ImageChops.multiply(base.getchannel("A"),mask))
        if layer=="armRight" and limbs.get("rightBackdrop"):
            points,color=limbs["rightBackdrop"]
            backup=Image.new("RGBA",base.size)
            ImageDraw.Draw(backup).polygon([(round(x*w),round(y*h)) for x,y in points],fill=color)
            backup.putalpha(ImageChops.multiply(backup.getchannel("A"),mask))
        else:
            backup=None
        base.putalpha(ImageChops.multiply(base.getchannel("A"),ImageChops.invert(mask)))
        if backup is not None:
            base.alpha_composite(backup)
        layers.insert(1,(layer,arm.crop(bounds),bounds))
    rb=RigBuilder(w,h,h/2)
    rb.canvas.canvas_width=w;rb.canvas.canvas_height=h
    rb.canvas.origin_x=w/2;rb.canvas.origin_y=h/2
    spec={"ParamAngleX":(-30,30,0),"ParamAngleY":(-30,30,0),"ParamBreath":(0,1,0),
          "ParamEyeLOpen":(0,1,1),"ParamEyeROpen":(0,1,1),"ParamMouthOpenY":(0,1,0),"ParamBodyAngleZ":(-10,10,0)}
    spec["ParamPetNod"]=(0,1,0)
    spec["ParamPetBow"]=(0,1,0)
    spec.update(ParamHairSide=(-1,1,0),ParamPetCape=(-1,1,0),ParamMouthForm=(-1,1,0),
                ParamEyeLSmile=(0,1,0),ParamEyeRSmile=(0,1,0))
    if marks.get("limbs"):
        spec.update(ParamPetWave=(-1,1,0),ParamPetArmRight=(-1,1,0),ParamPetStride=(-1,1,0),ParamPetSit=(0,1,0))
    key_values={k:([lo,0,hi] if k in ("ParamPetStride","ParamPetWave","ParamPetArmRight") else [lo,hi]) for k,(lo,hi,_) in spec.items()}
    for key in ("ParamEyeLOpen","ParamEyeROpen"):key_values[key]=[0,.34,.68,1]
    param={k:rb.add_param(k,lo,hi,default,key_values[k]) for k,(lo,hi,default) in spec.items()}
    textures=[]
    for n,(name,tex,(x,y,r,b)) in enumerate(layers):
        texfile=name+".png";tex.save(folder/texfile);textures.append(texfile)
        cols,rows=(22,32) if name=="body" else (14,14) if name.startswith("arm") else (8,6)
        gx,gy=np.meshgrid(np.linspace(x,r,cols),np.linspace(y,b,rows))
        uv=np.c_[((gx-x)/(r-x)).ravel(),(1-(gy-y)/(b-y)).ravel()].astype("f")
        px,py=gx.ravel(),gy.ravel()
        faces=[]
        for iy in range(rows-1):
            for ix in range(cols-1):
                a=iy*cols+ix;faces.extend([a,a+cols,a+1,a+1,a+cols,a+cols+1])
        def positions(dx,dy,breath,tilt,feature=0,wave=0,arm_right=0,stride=0,sit=0,nod=0,bow=0,
                      hair=0,cape=0,smile=0,px=px,py=py,name=name,x=x,r=r,y=y,b=b):
            weight=np.clip((.58*h-py)/(.25*h),0,1)
            lateral=tilt*w*.001*(1-py/h)
            xx=px+dx*w*.0008*weight+lateral
            yy=py+dy*h*.00048*weight-breath*h*.0045*(1-py/h)
            if name=="mouth":
                yy=yy+feature*(py-(y+b)*.5)*1.55
                yy-=smile*(b-y)*.21*((2*px-x-r)/(r-x))**2
            if name.startswith("lid"):
                yy-=smile*(b-y)*.08*(1-((2*px-x-r)/(r-x))**2)*np.sin(np.pi*(py-y)/(b-y))
            if name=="body":
                # Smooth spatial weights keep the face, hips and boots fixed.
                outer=np.clip((abs(px/w-.5)-.14)/.16,0,1)
                hair_weight=outer*np.exp(-((py/h-.31)/.115)**2)
                hem_weight=outer*np.exp(-((py/h-.61)/.125)**2)
                xx+=w*(.025*hair*hair_weight+.034*cape*hem_weight)
                yy+=h*.012*cape*hem_weight*np.sign(px/w-.5)
            if name in ("arm","armRight"):
                right=name=="armRight"
                shoulder_x,shoulder_y=limbs["rightShoulder" if right else "waveShoulder"]
                ax,ay=px-shoulder_x*w,py-shoulder_y*h
                lateral=1 if right else -1
                extend=arm_right if right else wave
                elbow=limbs.get("rightElbow" if right else "waveElbow",
                                [shoulder_x+lateral*.067,shoulder_y+.086])
                ex,ey=elbow[0]*w-shoulder_x*w,elbow[1]*h-shoulder_y*h
                # Blend the two bones around the joint. Keep a held wand rigid.
                along=(ax*ex+ay*ey)/max(1,ex*ex+ey*ey)
                weight=np.clip((along-.76)/.48,0,1)
                wand=right and min(u[1] for u in limbs["rightArm"])<shoulder_y-.07
                if wand:
                    extend*=.77
                    weight=np.maximum(weight,np.clip(((px/w-elbow[0])-.005)/.055,0,1))
                weight=weight*weight*(3-2*weight)
                bend=-lateral*extend*.42
                theta=-lateral*extend*.92-stride*.13
                if extend<0:
                    wrist=limbs.get("rightWrist" if right else "waveWrist",
                                    [shoulder_x+lateral*.142,shoulder_y+.143])
                    hand=((wrist[0]-shoulder_x)*w,(wrist[1]-shoulder_y)*h)
                    theta,bend=arm_ik((ex,ey),hand,((.5-shoulder_x)*w+lateral*.142*h,
                                                  (.512-shoulder_y)*h),lateral)
                    if wand:
                        # Keep the wand outside the face while the hand reaches the page.
                        bend=max(-.33,min(.33,bend))
                        theta=math.atan2(.512*h-shoulder_y*h,(.5-shoulder_x)*w+.15*h)-math.atan2(hand[1],hand[0])-.46*bend
                fx=ax+weight*((ax-ex)*(np.cos(bend)-1)-(ay-ey)*np.sin(bend))
                fy=ay+weight*((ax-ex)*np.sin(bend)+(ay-ey)*(np.cos(bend)-1))
                xx+=fx*np.cos(theta)-fy*np.sin(theta)-ax
                yy+=fx*np.sin(theta)+fy*np.cos(theta)-ay
            if name=="body" and marks.get("limbs"):
                hips=marks["limbs"]["hip"]
                lower=np.clip((py/h-hips)/(1-hips),0,1)
                side=np.clip((px/w-.50)*34,-1,1)
                swing=stride*side
                knee=np.sin(np.pi*lower)
                foot=np.clip((lower-.26)/.74,0,1)
                xx+=(swing*.060*foot+side*sit*.056*knee)*w
                yy-=((np.maximum(0,swing)*.065*foot)+sit*.11*lower)*h
            if limbs:
                yy+=sit*.079*h*np.clip((.86-py/h)/.32,0,1)
            # Advance the chest and foreshorten the face around the neck. The hips
            # and feet lie outside the deformation and serve as the planted base.
            vertical=py/h
            torso=np.clip((.69-vertical)/.34,0,1)
            torso=torso*torso*(3-2*torso)
            head=np.clip((.38-vertical)/.13,0,1)
            xx+=(px-w*.50)*nod*(.066*head+.035*torso)
            yy+=nod*h*(.030*torso+head*(.021+.13*(.28-vertical)))
            waist=limbs.get("hip",.57)
            # Keep the head at a constant offset above the neck. Compress the
            # torso between the neck and waist without flattening the face.
            above=np.clip((waist-vertical)/max(.10,waist-.31),0,1)
            yy+=bow*h*(.146*above**1.25)
            xx+=bow*(.09*(px-w*.5)*above+w*.038*above**1.4)
            return np.c_[(xx-w/2)/(h/2),(h/2-yy)/(h/2)].astype("f")
        keys=["ParamAngleX","ParamAngleY","ParamBreath","ParamBodyAngleZ"]
        extra={"eyeL":"ParamEyeLOpen","eyeR":"ParamEyeROpen","lidL":"ParamEyeLOpen","lidR":"ParamEyeROpen","mouth":"ParamMouthOpenY"}.get(name)
        if extra:keys.append(extra)
        if name=="body":keys.extend(("ParamHairSide","ParamPetCape"))
        if name=="mouth":keys.append("ParamMouthForm")
        if name.startswith("lid"):keys.append("ParamEye"+name[-1]+"Smile")
        if name=="body" and marks.get("limbs"):
            keys.append("ParamPetStride")
        if name=="arm":
            keys.extend(("ParamPetWave","ParamPetStride"))
        if name=="armRight":
            keys.extend(("ParamPetArmRight","ParamPetStride"))
        if limbs:
            keys.append("ParamPetSit")
        keys.append("ParamPetNod")
        keys.append("ParamPetBow")
        def deform(cell,ks=tuple(keys),pos=positions,feature_key=extra,name=name):
            values={key:key_values[key][i] for key,i in zip(ks,cell)}
            return pos(*(values[key] for key in ks[:4]),feature=values.get(feature_key,0),
                       wave=values.get("ParamPetWave",0),arm_right=values.get("ParamPetArmRight",0),stride=values.get("ParamPetStride",0),
                       sit=values.get("ParamPetSit",0),nod=values["ParamPetNod"],bow=values["ParamPetBow"],
                       hair=values.get("ParamHairSide",0),cape=values.get("ParamPetCape",0),
                       smile=values.get("ParamMouthForm",values.get("ParamEye"+name[-1]+"Smile",0)))
        mesh=Mesh(positions(0,0,0,0,1 if name.startswith("eye") else 0),uv,np.array(faces,dtype=np.uint16))
        rb.add_mesh(ArtMeshSpec(name,mesh,rb.add_part(name),texture_no=n,draw_order=500+n,bound_params=[param[k] for k in keys],deform=deform))
    # The outer hem can be hidden under a held prop. Reuse the opposite hem's UVs
    # behind the cutout, sharing the body deformation without altering its texture.
    if limbs.get("rightArm") and min(u[1] for u in limbs["rightArm"])<limbs["rightShoulder"][1]-.07:
        x0,y0,x1,y1=marks.get("hemBounds",[.61,.49,.84,.655])
        cols,rows=9,9
        xx,yy=np.meshgrid(np.linspace(x0,x1,cols),np.linspace(y0,y1,rows))
        ux,uy=xx.ravel(),yy.ravel()
        faces=[]
        for iy in range(rows-1):
            for ix in range(cols-1):
                a=iy*cols+ix
                faces.extend([a,a+cols,a+1,a+1,a+cols,a+cols+1])
        def hem(cell):
            sway=key_values["ParamPetCape"][cell[0]]
            sit=key_values["ParamPetSit"][cell[1]]
            outer=np.clip((ux-.64)/.16,0,1)*np.exp(-((uy-.61)/.125)**2)
            x=ux+.034*sway*outer
            y=uy+.012*sway*outer+.079*sit*np.clip((.86-uy)/.32,0,1)
            return np.c_[(x-.5)*2*w/h,1-2*y].astype("f")
        mesh=Mesh(hem((0,0)),np.c_[1-ux,1-uy].astype("f"),np.array(faces,dtype=np.uint16))
        rb.add_mesh(ArtMeshSpec("hemLining",mesh,rb.add_part("hemLining"),texture_no=0,draw_order=499,
                                bound_params=[param["ParamPetCape"],param["ParamPetSit"]],deform=hem))
    moc=rb.build()
    sections=moc.sections
    for index,mesh in enumerate(rb.meshes):
        if not mesh.name.startswith("lid"):continue
        dimensions=[rb.params[p].n_keys for p in mesh.bound_params]
        axis=next(i for i,p in enumerate(mesh.bound_params) if rb.params[p].pid.startswith("ParamEye"))
        start=sections["art_mesh_src.keyform_off"][index]
        for k,reverse in enumerate(product(*(range(n) for n in reversed(dimensions)))):
            sections["art_mesh_key_src.opacity"][start+k]=(1,.96,.33,0)[reverse[len(dimensions)-1-axis]]
    (folder/"pet.moc3").write_bytes(moc.to_bytes())
    model=dict(Version=3,FileReferences=dict(Moc="pet.moc3",Textures=textures),
               Groups=[dict(Target="Parameter",Name="EyeBlink",Ids=["ParamEyeLOpen","ParamEyeROpen"]),dict(Target="Parameter",Name="LipSync",Ids=["ParamMouthOpenY"])])
    (folder/"pet.model3.json").write_text(json.dumps(model,indent=2),"utf8")
    (folder/"landmarks.json").write_text(json.dumps(marks,indent=2),"utf8")
    return folder/"pet.model3.json"

if __name__=="__main__":
    build(sys.argv[1],sys.argv[2],json.loads(sys.argv[3]) if len(sys.argv)>3 else ILLYA)

