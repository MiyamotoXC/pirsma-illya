"""Run with .runtime/Scripts/python.exe. Read-only checks on the active product."""
import json
import math
from pathlib import Path
import unittest
import auto_landmarks as auto
import rig
import library as lib


class Binding(unittest.TestCase):
    def test_presets(self):
        for role,version in lib.read(lib.PACKS/"active.json").items():
            path=lib.PACKS/version
            pack=lib.read(path/"pack.json")
            original=Path(lib.draft(role)["model"]).with_name("landmarks.json")
            if not original.exists():continue
            known=lib.read(original)
            found=auto.portrait(path/pack["portrait"])
            for key in ("eyeL","eyeR","mouth"):
                self.assertLess(max(abs(x-y) for x,y in zip(known[key],found[key])),.02)
            data=auto.walking(lib.BASE/"场景/走路",role)
            for view in ("side","angle"):
                for leg in ("near","far"):
                    bone=data[view][leg]
                    self.assertLess(bone["hip"][1]+12,bone["knee"][1])
                    self.assertLess(bone["knee"][1]+12,bone["sole"][1])
                    self.assertGreater(len(bone["mask"].split()),6)

    def test_book_contacts(self):
        for side in (-1,1):
            upper=complex(45*side,86)
            hand=complex(111*side,148)
            target=complex(72*side,151)
            a,b=rig.arm_ik((upper.real,upper.imag),(hand.real,hand.imag),
                           (target.real,target.imag),side)
            def rot(angle):return complex(math.cos(angle),math.sin(angle))
            self.assertLess(abs(upper*rot(a)+(hand-upper)*rot(a+b)-target),1e-6)


if __name__=="__main__":unittest.main()
