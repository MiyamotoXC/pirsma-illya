"""Estimate rig coordinates from image data. Never changes the input artwork."""
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image


def runs(row, minimum=12):
    cuts=np.flatnonzero(np.diff(np.r_[False,row,False])).reshape(-1,2)
    return [(int(l),int(r)) for l,r in cuts if r-l>=minimum]


def pair(row, expected, minimum=22):
    candidates=runs(row,minimum)
    pairs=[(a,b) for i,a in enumerate(candidates) for b in candidates[i+1:]
           if 32<(sum(b)-sum(a))/2<390]
    if not pairs:
        return None
    def score(p):
        return sum(abs(sum(b)*.5-x)+.45*abs(b[1]-b[0]-52) for b,x in zip(p,expected))
    return min(pairs,key=score)


def span(pts):
    return " ".join(f"{round(x)},{round(y)}" for x,y in pts)


def walk_frame(file):
    with Image.open(file) as im:
        if im.size!=(768,768):
            raise ValueError("走路图需为 768 × 768")
        alpha=np.asarray(im.convert("RGBA"))[:,:,3]>96
    yy,xx=np.nonzero(alpha)
    if not len(yy) or alpha.mean()>.85:
        raise ValueError("需要透明背景的单人全身图")
    bottom=int(yy.max())
    height=bottom-int(yy.min())
    if height<430:
        raise ValueError("全身图占比太小")
    y=lambda ratio:round(bottom-height*(1-ratio))
    center=int(np.median(np.flatnonzero(alpha[y(.46)])))
    tracks={}
    for order in (range(y(.82),y(.68),-3),range(y(.82),bottom+1,3)):
        exp=[center-84,center+84]
        for row in order:
            selected=pair(alpha[row],exp)
            if not selected:continue
            coords=[(l+r)*.5 for l,r in selected]
            if row<y(.82) and (max(abs(x-t) for x,t in zip(coords,exp))>13 or
                               any(r-l>84 for l,r in selected)):break
            if row>y(.82) and max(abs(x-t) for x,t in zip(coords,exp))>54:continue
            exp=coords
            tracks[row]=selected
    if len(tracks)<35 or min(tracks)>y(.76) or max(tracks)<y(.93):
        raise ValueError("没有识别出两条分开的腿，请使用双脚分开的侧身走路图")
    def at(row):
        return tracks[min(tracks,key=lambda ry:abs(ry-row))]
    def mid(row,leg):
        return round(sum(at(row)[leg])*.5)
    knee=y(.765)
    hip=min(y(.653),min(tracks)-18)
    split=round(float(np.median([(mid(r,0)+mid(r,1))*.5 for r in tracks if knee-12<=r<=knee+20])))
    legs=[];border=[]
    for i,sign in enumerate((-1,1)):
        kx=mid(knee,i)
        hx=split+sign*22
        foot=np.argwhere(alpha[y(.90):])
        foot=foot[(foot[:,1]-split)*sign>0]
        if not len(foot):raise ValueError("鞋底不可见")
        sy=int(foot[:,0].max()+y(.90))
        sx=int(np.median(foot[foot[:,0]>=foot[:,0].max()-14,1]))
        if not 20<abs(sx-split)<240 or sy-knee<40:raise ValueError("无法确认鞋底位置")
        inside=[(split,hip)]
        outside=[(hx+sign*29,hip)]
        boundary=[(hx+sign*29,hip+8)]
        for row in range(min(tracks),bottom,9):
            l,r=at(row)[i]
            gap=(at(row)[0][1]+at(row)[1][0])*.5
            inside.append((max(gap,l-8) if i else min(gap,r+8),row))
            if row<=y(.85):
                runs_near=runs(alpha[row],5)
                neighbors=[a for a,b in runs_near if a>r] if i else [b for a,b in runs_near if b<l]
                margin=min(14,max(0,((min(neighbors)-r if i else l-max(neighbors))//2))) if neighbors else 14
                x=r+margin if i else l-margin
                boundary.append((x,row))
                outside.append((x,row))
            else:
                outside.append((r+13 if i else l-13,row))
        border.append(boundary)
        outside.append((sx+sign*90,bottom+3))
        inside.append((split,bottom+3))
        legs.append(dict(mask=span(outside+inside[::-1]),hip=[hx,hip],knee=[kx,knee],
                         sole=[sx,sy],center=split+sign*9))
    # Follow the outer edge of the thighs to keep capes with the upper body.
    edge=span([(690,y(.91))]+border[1][::-1]+border[0]+[(35,y(.92))])
    return legs,edge,len(tracks)


def walking(directory,role):
    result={"version":1}
    for view in ("side","angle"):
        choices=[walk_frame(directory/f"{role}-{view}-{i}.png") for i in range(2)]
        frame=max(range(2),key=lambda i:choices[i][2])
        far,near=choices[frame][0]
        far["frame"]=near["frame"]=frame
        result[view]=dict(far=far,near=near,edges=[c[1] for c in choices])
    return result


def _estimate_portrait(rgba, mask, top, height, h, w, band, face_band, width_ratio, scale, dark_thresh=112):
    """按指定头身比例在面部区间内定位双眼、嘴部、颈轴与四肢关节。"""
    def row(v):
        return round(top + v * height)
    face_pixels = np.nonzero(mask[row(face_band[0]):row(face_band[1])])[1]
    if not len(face_pixels):
        raise ValueError("未找到正面轮廓")
    center = float(np.median(face_pixels))
    width = height * width_ratio
    def pt(u, v):
        return [round(float(np.clip((center + u * width) / w, 0, 1)), 5), round(row(v) / h, 5)]
    def rect(u, v, du, dv):
        return pt(u - du, v - dv) + pt(u + du, v + dv)
    dark = mask & (rgba[:, :, :3].mean(axis=2) < dark_thresh)
    a, b = row(band[0]), row(band[1])
    left, right = max(0, int(center - .14 * width)), min(w, int(center + .14 * width))
    stripe = dark[a:b, left:right]
    if stripe.size == 0 or stripe.sum() < 10:
        raise ValueError("眼睛特征不足")
    half = stripe.shape[1] // 2
    score = np.minimum(stripe[:, :half].sum(1), stripe[:, half:].sum(1))
    score = np.convolve(score, np.ones(max(1, int(height * .026 * scale))), mode="same")
    peak = int(np.argmax(score))
    eye = (a + peak - top) / height + .008 * scale
    if score[peak] < 4:
        raise ValueError("无法定位双眼")
    pupils = []
    for sign in (-1, 1):
        x = int(center + sign * .066 * width)
        start = max(0, round(x - width * .05))
        region = dark[row(eye - .023 * scale):row(eye + .021 * scale), start:round(x + width * .05)]
        cols = np.nonzero(region)[1]
        if not len(cols):
            raise ValueError("眼睛定位不明确")
        pupils.append(start + float(np.median(cols)))
    center = sum(pupils) / 2
    gap = (pupils[1] - pupils[0]) / (2 * width)
    if not .032 < gap < .125:
        raise ValueError("双眼间距异常")
    marks = dict(
        eyeL=rect(-gap, eye, .045 * scale, .029 * scale),
        eyeR=rect(gap, eye, .045 * scale, .029 * scale),
        mouth=rect(0, eye + .052 * scale, .028 * scale, .010 * scale),
        pivot=pt(0, eye + .081 * scale),
    )
    shoulder_base = eye + .125 * scale if scale < 0.8 else .339
    arm_span = .22 if scale < 0.8 else .20
    limbs = {"hip": pt(0, .54 if scale < 0.8 else .59)[1]}
    for name, sign in (("wave", -1), ("right", 1)):
        if scale >= 0.8:
            arm = [(.079, .339), (.119, .344), (.163, .422), (.287, .49), (.297, .535),
                   (.24, .551), (.135, .465), (.093, .402)]
            limbs[name + "Arm"] = [pt(sign * x, y) for x, y in arm]
            for joint, x, y in (("Shoulder", .097, .359), ("Elbow", .158, .445), ("Wrist", .237, .506)):
                limbs[name + joint] = pt(sign * x, y)
        else:
            s0 = shoulder_base
            arm = [(.075, s0), (.115, s0 + .01), (.145, s0 + .10), (.215, s0 + arm_span), (.22, s0 + arm_span + .04),
                   (.175, s0 + arm_span + .05), (.115, s0 + .14), (.082, s0 + .06)]
            limbs[name + "Arm"] = [pt(sign * x, y) for x, y in arm]
            for joint, x, y in (("Shoulder", .092, s0 + .02), ("Elbow", .135, s0 + .11), ("Wrist", .185, s0 + arm_span)):
                limbs[name + joint] = pt(sign * x, y)
    marks["limbs"] = limbs
    return marks


def portrait(file):
    with Image.open(file) as im:
        rgba = np.asarray(im.convert("RGBA"))
    mask = rgba[:, :, 3] > 100
    h, w = mask.shape
    yy, xx = np.nonzero(mask)
    if len(yy) < 100 or mask.mean() > .84:
        raise ValueError("需要透明全身立绘")
    top, bottom = int(yy.min()), int(yy.max())
    height = bottom - top
    if height < 240:
        raise ValueError("立绘高度不足")
    # 依次匹配 2.5 头身 Q 版、2 头身大头 Q 版、常规二次元立绘比例与浅色瞳孔立绘
    profiles = [
        ((.136, .247), (.12, .24), .75, 1.0, 112),
        ((.25, .43), (.18, .44), .85, 1.15, 148),
        ((.055, .175), (.045, .18), .52, .65, 112),
        ((.10, .26), (.08, .25), .68, .92, 152),
    ]
    last_err = None
    for band, face_band, width_ratio, scale, thresh in profiles:
        try:
            return _estimate_portrait(rgba, mask, top, height, h, w, band, face_band, width_ratio, scale, dark_thresh=thresh)
        except ValueError as err:
            last_err = err
    raise last_err


if __name__=="__main__":
    try:
        src=Path(sys.argv[2])
        result=walking(src,sys.argv[3]) if sys.argv[1]=="walk" else portrait(src)
        print(json.dumps(result))
    except (ValueError,OSError,IndexError) as exc:
        print(json.dumps({"error":str(exc)}))

