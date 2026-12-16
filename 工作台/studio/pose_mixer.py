"""Per-model expression, transition and secondary-motion layer (seconds)."""
import math

# Lid opening, eye smile, lip curve, jaw, head roll, brow height
FACES = {
    "neutral": (1., 0., 0., 0., 0., 0.),
    "happy": (.88, .9, .85, .14, 4., .22),
    "content": (.06, 1., .65, .03, -4., .12),
    "surprise": (1., 0., -.22, .48, -2., .8),
    "sleepy": (.05, 0., .08, 0., 2., -.2),
}
SPRINGS = {"ParamBodyAngleZ": 25., "ParamPetWave": 39., "ParamPetArmRight": 36.,
           "ParamHairFront": 15., "ParamHairBack": 10., "ParamHairSide": 12.,
           "ParamPetSkirt": 14., "ParamPetCape": 9.}


class PoseMixer:
    def __init__(self):
        self.reset()

    def reset(self):
        self.last = {}
        self.source = {}
        self.springs = {}
        self.face = FACES["neutral"]
        self.clock = None
        self.start = 0.

    def spring(self, key, target, dt):
        x, v = self.springs.get(key, (target, 0.))
        omega = SPRINGS[key]
        steps = max(1, math.ceil(dt*160))
        step = dt/steps
        for _ in range(steps):
            v += step*(omega*omega*(target-x) - 1.66*omega*v)
            x += step*v
        self.springs[key] = x, v
        return x

    def apply(self, pose, now, changed, expression, action, mouth, channels):
        dt = .016 if self.clock is None else max(0., min(.1, now-self.clock))
        self.clock = now
        target = FACES.get(expression, FACES["neutral"])
        gain = 1-math.exp(-dt/.075)
        self.face = tuple(x+(y-x)*gain for x,y in zip(self.face, target))
        opening, smile, curve, jaw, roll, brow = self.face
        for side in "LR":
            eye = "ParamEye"+side+"Open"
            if action not in ("nod","bow","sleep"):
                pose[eye] *= opening
            pose["ParamEye"+side+"Smile"] = smile
            pose["ParamBrow"+side+"Y"] = brow
        pose["ParamMouthForm"] = curve
        pose["ParamMouthOpenY"] = max(mouth, pose["ParamMouthOpenY"], jaw if not mouth else 0.)
        pose["ParamAngleZ"] += roll
        pose["ParamBodyAngleZ"] = max(-10., min(10., pose["ParamBodyAngleZ"]+roll*.55))
        if changed:
            self.source = self.last.copy()
            self.start = now
        ratio = min(1., max(0., (now-self.start)/.18))
        weight = ratio*ratio*(3-2*ratio)
        for key, value in self.source.items():
            pose[key] = value + (pose.get(key, 0.)-value)*weight
        sway = max(-1., min(1., pose["ParamBodyAngleZ"]*.08 + pose["ParamAngleX"]*.02))
        for key, omega in SPRINGS.items():
            goal = pose.get(key, -sway)
            value = self.spring(key, goal, dt)
            if key in ("ParamPetWave","ParamPetArmRight"):
                # Never let a settling wave overshoot into the book-holding pose.
                if goal==0 and value*self.last.get(key,0.)<=0:
                    self.springs[key]=(0.,0.)
                    value=0.
                value = min(1., max(-1., value))
            pose[key] = value
        self.last = {key: pose[key] for key in channels if key in pose}

