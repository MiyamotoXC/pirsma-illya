"""Render the two original loopable clock sounds for embedding in the WPF player."""
import math
from pathlib import Path
import wave
from array import array

RATE = 44100

def render(name, seconds, events, electronic=False):
    samples = [0.0] * round(seconds*RATE)
    for start, midi, length, gain in events:
        f = 440 * 2 ** ((midi-69)/12)
        offset = round(start*RATE)
        for i in range(min(len(samples)-offset,round(length*RATE))):
            t = i/RATE
            p = math.tau*f*t
            edge = min(1,t/.009,(length-t)/.035)
            if electronic:
                tone = math.sin(p) + .17*math.sin(2*p)
            else:
                tone = (math.sin(p) + .26*math.sin(p*2.007)*math.exp(-6*t)
                        + .16*math.sin(p*3.01)*math.exp(-10*t)) * math.exp(-3.9*t)
            samples[offset+i] += gain*edge*tone
    scale = .31 / math.sqrt(sum(x*x for x in samples)/len(samples))
    pcm = array('h',(round(30100*math.tanh(scale*x)) for x in samples))
    with wave.open(str(Path(__file__).with_name(name+'.wav')), 'wb') as w:
        w.setparams((1,2,RATE,0,'NONE','not compressed'))
        w.writeframes(pcm.tobytes())

melody = [(0,74),(.24,78),(.48,81),(.96,86),(1.44,85),(1.68,81),
          (2.16,83),(2.4,79),(2.64,76),(3.12,81),(3.36,78),(3.84,86)]
render('starlight',4.96,[(start,key,1.1,1) for start,key in melody]+
       [(i*.48,key,1.0,.51) for i,key in enumerate([62,69,66,69,67,71,64,69,62])])
render('pulse',2.4,[(group+i*.19,81+i%2*5,.15,1) for group in [0,1.1] for i in range(4)],True)
