"""End-to-end tests for one-click workflow, free/paid routing, and MCP exposure."""
import shutil
import unittest
import uuid
from unittest.mock import patch

import library as lib
import mcp_server
import online
import pipeline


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
        ):
            self.assertIn(required, listed)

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
