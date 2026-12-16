"""End-to-end tests for one-click workflow, free/paid routing, and MCP exposure."""
import shutil
import unittest
import uuid
from unittest.mock import patch

import library as lib
import mcp_server
import motion_designer
import online
import pipeline
import planner


class PipelineTest(unittest.TestCase):
    def test_tier_routing_and_paid_guard(self):
        with patch.object(online, "CONFIG", online.TEMPLATE), patch("http.client.HTTPSConnection") as conn:
            free_caps = pipeline.tier_capabilities("free")
            self.assertEqual(free_caps["tier"], "free")
            self.assertFalse(free_caps["paid_ready"])
            self.assertEqual(free_caps["routes"]["dialogue"], "local-template")

            paid_caps = pipeline.tier_capabilities("paid")
            self.assertEqual(paid_caps["tier"], "paid")
            self.assertFalse(paid_caps["paid_ready"])

            with self.assertRaises(ValueError):
                pipeline.run_workflow(
                    product="should-not-create",
                    role="demo",
                    name="Demo",
                    tier="paid",
                    allow_fallback=False,
                )
            conn.assert_not_called()

    def test_mcp_exposes_workflow_tools(self):
        listed = {t["name"] for t in mcp_server.dispatch("tools/list", {})["tools"]}
        for required in (
            "workflow_capabilities",
            "create_product",
            "switch_product",
            "extract_portrait",
            "auto_rig",
            "verify_product",
            "generate_pet_workflow",
            "design_motion",
            "research_character",
            "rate_voice",
        ):
            self.assertIn(required, listed)

    def test_custom_keyword_motion_smoothness(self):
        res = motion_designer.design_motion("害羞转圈欢呼", seconds=2.4, loop=False, tier="free")
        m = res["motion"]
        self.assertEqual(m["seconds"], 2.4)
        self.assertFalse(m["loop"])
        self.assertTrue(len(m["tracks"]) >= 3)
        for ch, pts in m["tracks"].items():
            lo, hi, rest = motion_designer.TRACK_SPEC[ch]
            self.assertEqual(pts[0][0], 0.0)
            self.assertEqual(pts[-1][0], 1.0)
            self.assertEqual(pts[0][1], rest)
            self.assertEqual(pts[-1][1], rest)
            for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
                self.assertGreater(t1, t0)
                self.assertTrue(lo <= v0 <= hi and lo <= v1 <= hi)

    def test_plan_edit_produce_and_voice_rating(self):
        active = lib.read(lib.PRODUCTS / "魔伊" / "角色包" / "active.json")
        sample_portrait = lib.PRODUCTS / "魔伊" / "角色包" / active["illya"] / "portrait.png"
        prev_product = lib.BASE.name
        temp_product = "ci-plan-" + uuid.uuid4().hex[:8]
        temp_dir = lib.PRODUCTS / temp_product
        try:
            plan = planner.research_character("测试精灵", work="原创", tier="free")
            plan["recommended_actions"] = ["害羞捂脸", "开心欢呼"]
            plan["dialogue_plan"][0]["text"] = "自定义开场白！"
            plan["dialogue_plan"][0]["emotion"] = "元气开心"
            plan["dialogue_plan"][0]["toneNote"] = "语速稍慢、句尾带笑意"
            res = planner.produce_from_plan(
                product=temp_product,
                role="elf",
                plan=plan,
                image_path=str(sample_portrait),
                tier="free",
                skip_rig=True,
                skip_verify=True,
            )
            self.assertEqual(len(res["output"]["custom_motions"]), 2)
            d = lib.draft("elf")
            startup = next(l for l in d["lines"] if "startup" in l["events"])
            self.assertEqual(startup["text"], "自定义开场白！")
            self.assertEqual(startup["toneNote"], "语速稍慢、句尾带笑意")
            rated = lib.rate_voice("elf", startup["id"], 5, review_note="语气很自然", tone_note="句尾上扬", emotion="元气开心")
            self.assertEqual(rated["rating"], 5)
            self.assertEqual(rated["reviewNote"], "语气很自然")

            # Enforce max 10 custom special motions (already have 2 from plan)
            for kw in ("生气跺脚", "鞠躬感谢", "歪头思考", "挥舞魔杖", "伸懒腰", "点头答应", "摇头拒绝", "转圈跳舞"):
                m = motion_designer.design_motion(kw, tier="free")["motion"]
                motion_designer.save_motion(m, product=temp_product)
            self.assertEqual(len(motion_designer.list_custom_motions(temp_product)), 10)
            with self.assertRaises(ValueError):
                extra = motion_designer.design_motion("额外第十一个动作", tier="free")["motion"]
                motion_designer.save_motion(extra, product=temp_product)
            # Deleting one frees a slot
            first_id = motion_designer.list_custom_motions(temp_product)[0]["id"]
            motion_designer.delete_motion(first_id, product=temp_product)
            self.assertEqual(len(motion_designer.list_custom_motions(temp_product)), 9)

            # Enforce single-role mode for non-魔伊 products
            self.assertTrue(lib.is_team_enabled("魔伊"))
            self.assertFalse(lib.is_team_enabled(temp_product))
            with self.assertRaises(ValueError):
                pipeline.run_workflow(
                    product=temp_product,
                    role="second_role",
                    name="第二个角色",
                    tier="free",
                    image_path=str(sample_portrait),
                    skip_rig=True,
                    skip_verify=True,
                )
        finally:
            lib.switch_product(prev_product)
            if temp_dir.exists():
                shutil.rmtree(temp_dir, ignore_errors=True)

    def test_end_to_end_local_reference_workflow(self):
        # Use existing transparent portrait from active illya pack as local input
        active = lib.read(lib.PRODUCTS / "魔伊" / "角色包" / "active.json")
        sample_portrait = lib.PRODUCTS / "魔伊" / "角色包" / active["illya"] / "portrait.png"
        self.assertTrue(sample_portrait.is_file())

        prev_product = lib.BASE.name
        temp_product = "ci-smoke-" + uuid.uuid4().hex[:8]
        temp_dir = lib.PRODUCTS / temp_product
        try:
            res = pipeline.run_workflow(
                product=temp_product,
                role="smoke",
                name="测试角色",
                work="SmokeTest",
                tier="free",
                image_path=str(sample_portrait),
            )
            self.assertEqual(res["stages"]["init"]["status"], "done")
            self.assertEqual(res["stages"]["portrait"]["status"], "done")
            self.assertEqual(res["stages"]["rig"]["status"], "done")
            self.assertEqual(res["stages"]["voice"]["status"], "done")
            self.assertEqual(res["stages"]["publish"]["status"], "done")
            self.assertTrue(res["output"]["verified"], msg=str(res["stages"].get("verify")))

            # Second run should resume without redoing portrait/rig/voice
            res2 = pipeline.run_workflow(
                product=temp_product,
                role="smoke",
                name="测试角色",
                work="SmokeTest",
                tier="free",
                image_path=str(sample_portrait),
                skip_verify=True,
            )
            self.assertEqual(res2["stages"]["rig"]["detail"], res["stages"]["rig"]["detail"])
        finally:
            lib.switch_product(prev_product)
            if temp_dir.exists():
                shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
