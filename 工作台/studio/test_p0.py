"""Offline regression checks. Run with python 工作台/studio/test_p0.py."""
import json
import os
import unittest
from unittest.mock import patch
import online
import mcp_server
from pose_mixer import PoseMixer, FACES


class P0(unittest.TestCase):
    def test_default_offline(self):
        with patch.object(online, "CONFIG", online.TEMPLATE), patch("http.client.HTTPSConnection") as conn:
            self.assertFalse(online.status()["enabled"])
            self.assertEqual(online.settings()["api_key"],"")
            response=mcp_server.dispatch("tools/call",{"name":"online_text","arguments":{"text":"test"}})
            self.assertTrue(response["isError"])
            conn.assert_not_called()

    def test_text(self):
        cfg=dict(enabled=True,endpoint="https://example.invalid/v1/chat/completions",
                 model="mock",api_key="test-only",routes={"emotion":"mood"})
        with patch.dict(os.environ,{"PET_ONLINE_API_KEY":""}),patch.object(online,"settings",return_value=cfg),patch("http.client.HTTPSConnection") as connect:
            svc=connect.return_value
            resp=svc.getresponse.return_value
            resp.status=200
            resp.read.return_value=b'{"choices":[{"message":{"content":"happy"}}]}'
            self.assertEqual(online.request_text("test","emotion"),"happy")
            args=svc.request.call_args.args
            self.assertEqual(json.loads(args[2])["model"],"mood")
            self.assertEqual(args[3]["Authorization"],"Bearer test-only")
            self.assertNotIn("test-only",str(online.status()))
            resp.status=302
            with self.assertRaises(RuntimeError):online.request_text("test")
            self.assertEqual(svc.request.call_count,2)
            cfg["endpoint"]="http://example.invalid/insecure"
            with self.assertRaises(ValueError):online.request_text("test")
            self.assertEqual(svc.request.call_count,2)

    def test_springs_and_face(self):
        mixer=PoseMixer()
        for i in range(480):
            expression=list(FACES)[i//60] if i<300 else "neutral"
            pose=dict(ParamEyeLOpen=1.,ParamEyeROpen=1.,ParamMouthOpenY=0.,ParamAngleZ=0.,
                      ParamBodyAngleZ=7 if i<180 else 0.,ParamAngleX=0.,ParamPetWave=float(i<120))
            mixer.apply(pose,i/60,i%60==0,expression,"idle",.33,{"ParamBodyAngleZ","ParamPetWave"})
            self.assertGreaterEqual(pose["ParamMouthOpenY"],.33)
            self.assertTrue(0<=pose["ParamPetWave"]<=1)
            if i==179:
                self.assertLess(pose["ParamEyeLOpen"],.1)
                self.assertLess(pose["ParamHairSide"],-.2)
        self.assertAlmostEqual(pose["ParamPetCape"],0.,places=4)
        self.assertAlmostEqual(pose["ParamEyeLOpen"],1.,places=4)


if __name__=="__main__":
    unittest.main()
