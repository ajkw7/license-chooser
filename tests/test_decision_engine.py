from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.constants import LICENSE_FILE, TREE_FILE
from app.decision_engine import DecisionEngine


class TestDecisionEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        base = Path(self.directory.name)

        self.tree = base / "tree.json"
        self.licenses = base / "licenses.json"

        self.tree.write_text(
            json.dumps(
                {
                    "start": "start",
                    "nodes": {
                        "start": {
                            "type": "question",
                            "question": "Choose?",
                            "answers": [
                                {
                                    "id": "yes",
                                    "text": "Yes",
                                    "next": "second",
                                },
                                {
                                    "id": "no",
                                    "text": "No",
                                    "result": "MIT",
                                    "explanation": "Simple choice.",
                                },
                            ],
                        },
                        "second": {
                            "type": "question",
                            "question": "Continue?",
                            "answers": [
                                {
                                    "id": "done",
                                    "text": "Done",
                                    "result": "Apache-2.0",
                                }
                            ],
                        },
                    },
                }
            ),
            encoding="utf-8",
        )

        self.licenses.write_text(
            json.dumps(
                {
                    "licenses": {
                        "MIT": {
                            "name": "MIT License",
                            "spdx": "MIT",
                            "category": "Permissive",
                            "description": "Permissive",
                            "permissions": ["Commercial use"],
                            "conditions": ["Keep notice"],
                            "limitations": ["No warranty"],
                            "url": "https://choosealicense.com/licenses/mit/",
                        },
                        "Apache-2.0": {
                            "name": "Apache License 2.0",
                            "spdx": "Apache-2.0",
                            "category": "Permissive",
                            "description": "Permissive with patents",
                            "permissions": ["Patent use"],
                            "conditions": ["State changes"],
                            "limitations": ["No warranty"],
                            "url": "https://choosealicense.com/licenses/apache-2.0/",
                        },
                    }
                }
            ),
            encoding="utf-8",
        )

        self.engine = DecisionEngine(self.tree, self.licenses)

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_navigation(self) -> None:
        self.engine.answer("yes")
        self.assertEqual(self.engine.current_question().id, "second")

    def test_previous(self) -> None:
        self.engine.answer("yes")
        self.assertTrue(self.engine.previous())
        self.assertEqual(self.engine.current_question().id, "start")

    def test_previous_after_recommendation(self) -> None:
        result = self.engine.answer("no")
        self.assertIsNotNone(result)
        self.assertTrue(self.engine.previous())
        self.assertEqual(self.engine.current_question().id, "start")
        self.assertFalse(self.engine.has_previous())

    def test_recommendation_and_trail(self) -> None:
        self.engine.answer("yes")
        result = self.engine.answer("done")
        self.assertIsNotNone(result)
        self.assertEqual(result.license.spdx, "Apache-2.0")
        self.assertEqual(len(result.trail), 2)
        self.assertEqual(result.trail[0].answer_text, "Yes")
        self.assertEqual(result.trail[1].answer_text, "Done")

    def test_progress(self) -> None:
        self.assertEqual(self.engine.progress(), (1, 2))
        self.engine.answer("yes")
        self.assertEqual(self.engine.progress(), (2, 2))

    def test_restart(self) -> None:
        self.engine.answer("yes")
        self.engine.restart()
        self.assertEqual(self.engine.current_question().id, "start")
        self.assertFalse(self.engine.has_previous())

    def test_catalog_helpers(self) -> None:
        all_items = self.engine.all_licenses()
        self.assertEqual([item.spdx for item in all_items], ["Apache-2.0", "MIT"])
        self.assertEqual(self.engine.get_license("MIT").name, "MIT License")
        self.assertEqual(self.engine.categories(), ["Permissive"])

    def test_invalid_license_reference(self) -> None:
        self.tree.write_text(
            json.dumps(
                {
                    "start": "start",
                    "nodes": {
                        "start": {
                            "type": "question",
                            "question": "Invalid",
                            "answers": [{"id": "bad", "text": "Bad", "result": "UNKNOWN"}],
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            DecisionEngine(self.tree, self.licenses)

    def test_invalid_node_reference(self) -> None:
        self.tree.write_text(
            json.dumps(
                {
                    "start": "start",
                    "nodes": {
                        "start": {
                            "type": "question",
                            "question": "Invalid",
                            "answers": [{"id": "bad", "text": "Bad", "next": "missing"}],
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            DecisionEngine(self.tree, self.licenses)

    def test_cycle_detection(self) -> None:
        self.tree.write_text(
            json.dumps(
                {
                    "start": "a",
                    "nodes": {
                        "a": {
                            "type": "question",
                            "question": "A?",
                            "answers": [{"id": "to_b", "text": "B", "next": "b"}],
                        },
                        "b": {
                            "type": "question",
                            "question": "B?",
                            "answers": [{"id": "to_a", "text": "A", "next": "a"}],
                        },
                    },
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            DecisionEngine(self.tree, self.licenses)

    def test_duplicate_answer_id(self) -> None:
        self.tree.write_text(
            json.dumps(
                {
                    "start": "start",
                    "nodes": {
                        "start": {
                            "type": "question",
                            "question": "Dup?",
                            "answers": [
                                {"id": "same", "text": "One", "result": "MIT"},
                                {"id": "same", "text": "Two", "result": "MIT"},
                            ],
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            DecisionEngine(self.tree, self.licenses)

    def test_both_next_and_result_rejected(self) -> None:
        self.tree.write_text(
            json.dumps(
                {
                    "start": "start",
                    "nodes": {
                        "start": {
                            "type": "question",
                            "question": "Ambiguous?",
                            "answers": [
                                {
                                    "id": "both",
                                    "text": "Both",
                                    "next": "start",
                                    "result": "MIT",
                                }
                            ],
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            DecisionEngine(self.tree, self.licenses)

    def test_empty_answers_rejected(self) -> None:
        self.tree.write_text(
            json.dumps(
                {
                    "start": "start",
                    "nodes": {
                        "start": {
                            "type": "question",
                            "question": "Empty?",
                            "answers": [],
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            DecisionEngine(self.tree, self.licenses)


class TestBundledData(unittest.TestCase):
    def test_all_licenses_valid_and_reachable(self) -> None:
        engine = DecisionEngine(TREE_FILE, LICENSE_FILE)
        licenses = engine.all_licenses()
        self.assertEqual(len(licenses), 40)

        for info in licenses:
            self.assertTrue(info.url.startswith("https://"))
            self.assertTrue(info.category)

        reachable_nodes: set[str] = set()
        reachable_licenses: set[str] = set()
        stack = [engine._tree["start"]]

        while stack:
            node_id = stack.pop()
            if node_id in reachable_nodes:
                continue
            reachable_nodes.add(node_id)
            for answer in engine._questions[node_id].answers:
                if answer.next_node:
                    stack.append(answer.next_node)
                if answer.result:
                    reachable_licenses.add(answer.result)

        self.assertEqual(reachable_nodes, set(engine._questions.keys()))
        self.assertEqual(reachable_licenses, set(engine._licenses.keys()))

    def test_ecl_and_mulan_are_permissive(self) -> None:
        engine = DecisionEngine(TREE_FILE, LICENSE_FILE)
        self.assertEqual(engine.get_license("ECL-2.0").category, "Permissive")
        self.assertEqual(engine.get_license("MulanPSL-2.0").category, "Permissive")

        engine.answer("code")
        engine.answer("permissive")
        engine.answer("yes_other")
        result = engine.answer("ecl")
        self.assertIsNotNone(result)
        self.assertEqual(result.license.spdx, "ECL-2.0")

    def test_patent_and_network_terms(self) -> None:
        engine = DecisionEngine(TREE_FILE, LICENSE_FILE)
        network = "Network use counts as distribution"
        for spdx, counts_network_use in (
            ("MS-PL", False),
            ("EUPL-1.1", True),
            ("EUPL-1.2", True),
            ("OSL-3.0", True),
        ):
            info = engine.get_license(spdx)
            self.assertIn("Patent use", info.permissions, spdx)
            self.assertEqual(network in info.conditions, counts_network_use, spdx)

    def test_mspl_is_offered_with_patent_licenses(self) -> None:
        engine = DecisionEngine(TREE_FILE, LICENSE_FILE)
        for answer in ("code", "permissive", "yes_other"):
            engine.answer(answer)
        self.assertEqual(engine.answer("mspl").license.spdx, "MS-PL")

        others = engine._tree["nodes"]["permissive_other_pick"]["answers"]
        self.assertNotIn("MS-PL", [answer["result"] for answer in others])

    def test_mit_reached_in_four_steps(self) -> None:
        engine = DecisionEngine(TREE_FILE, LICENSE_FILE)
        engine.answer("code")
        engine.answer("permissive")
        engine.answer("no")
        result = engine.answer("mit")
        self.assertIsNotNone(result)
        self.assertEqual(result.license.spdx, "MIT")
        self.assertLessEqual(len(result.trail), 4)
