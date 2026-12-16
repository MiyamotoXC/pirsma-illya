"""Shared local cleanup for synthetic speech only. Never feed training or native clips here."""
import array, math, os, subprocess, uuid, wave
from contextlib import contextmanager
from pathlib import Path

VERSION="clean-v1"
# A fixed, low noise floor avoids teaching the denoiser that a quiet syllable is noise.
FILTER=("highpass=f=68,adeclick=w=25:o=75:t=5,"
        "afftdn=nr=7:nf=-48:tn=0:gs=5,"
        "loudnorm=I=-18:TP=-2:LRA=7,aresample=44100,"
        "alimiter=limit=0.87:level=0:latency=1,afade=t=in:d=0.004,"
        "areverse,afade=t=in:d=0.006,areverse")

@contextmanager
def sibling(path):
    # A private Windows TemporaryDirectory can transfer a sandbox-only ACL on rename.
    temp=Path(path).with_name("."+uuid.uuid4().hex+".wav")
    try:
        yield temp
    finally:
        temp.unlink(missing_ok=True)

def inspect(path):
    with wave.open(str(path)) as wav:
        if wav.getparams()[:3]!=(1,2,44100):
            raise ValueError("需为 44.1 kHz 单声道 PCM16")
        data=array.array("h",wav.readframes(wav.getnframes()))
        if len(data)!=wav.getnframes() or len(data)<8820:
            raise ValueError("音频截断或太短")
    peak=max(abs(min(data)),max(data))
    rms=math.sqrt(sum(x*x for x in data)/len(data))
    if peak>=32600 or peak<1200 or rms<180:
        raise ValueError(f"削波或电平异常 {peak} {rms:.1f}")
    return dict(seconds=round(len(data)/44100,4),peak_db=round(20*math.log10(peak/32768),2),
                rms_db=round(20*math.log10(rms/32768),2))

def trim_pauses(path):
    """Shorten only long near-silent spans. Leave a guard for soft consonants."""
    path=Path(path)
    with wave.open(str(path)) as f:
        assert f.getparams()[:3]==(1,2,44100)
        a=array.array("h",f.readframes(f.getnframes()))
    blocks=[i for i in range(0,len(a),441) if max(map(abs,a[i:i+441]))>260]
    if len(blocks)<8:raise ValueError("缺少可辨语音")
    start=max(0,blocks[0]-5292)
    result=array.array("h")
    for prev,nxt in zip(blocks,blocks[1:]):
        if nxt-prev>33075:
            result.extend(a[start:prev+11025])
            start=nxt-8820
    result.extend(a[start:blocks[-1]+8820])
    if len(result)==len(a):return inspect(path)
    with sibling(path) as out:
        with wave.open(str(out),"wb") as f:
            f.setparams((1,2,44100,0,"NONE","not compressed"))
            f.writeframes(result.tobytes())
        stats=inspect(out)
        os.replace(out,path)
    return stats

def clean(path,target=None):
    path=Path(path)
    target=Path(target or path)
    with wave.open(str(path)) as inp:
        original=inp.getnframes()/inp.getframerate()
    with sibling(target) as output:
        subprocess.run(["ffmpeg","-nostdin","-v","error","-i",str(path),"-af",FILTER,
                        "-ac","1","-ar","44100","-c:a","pcm_s16le",str(output)],check=True)
        result=inspect(output)
        if abs(result["seconds"]-original)>.06:
            raise ValueError("降噪后时长异常")
        result=trim_pauses(output)
        os.replace(output,target)
    return result
