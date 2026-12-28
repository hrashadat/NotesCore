import unittest
from unittest.mock import patch

import eval as evaluator


class EvaluationTests(unittest.TestCase):
    def test_grounded_case_checks_source_and_expected_terms(self):
        case = {
            "question": "Question",
            "expected_source": "Calculus",
            "expected_answer_terms": ["törəmə", "toxunan"],
        }
        with patch.object(
            evaluator,
            "_ask_api",
            return_value={
                "answer": "Törəmə əyrinin toxunan xəttini təsvir edir.",
                "sources": ["Calculus Əsas Qeydləri.pdf (səhifə 1)"],
            },
        ):
            result = evaluator._evaluate_case(case, "http://localhost")

        self.assertEqual(result, (True, [], True, True))

    def test_unanswerable_case_requires_explicit_refusal(self):
        case = {"question": "Question", "expect_refusal": True}
        with patch.object(
            evaluator,
            "_ask_api",
            return_value={
                "answer": "Bu məlumat qeydlərdə yoxdur.",
                "sources": [],
            },
        ):
            result = evaluator._evaluate_case(case, "http://localhost")

        self.assertEqual(result, (True, [], False, False))

    def test_request_failure_counts_as_source_and_grounding_miss(self):
        case = {
            "question": "Question",
            "expected_source": "Calculus",
            "expected_answer_terms": ["törəmə"],
        }
        with patch.object(
            evaluator,
            "_ask_api",
            side_effect=RuntimeError("unavailable"),
        ):
            result = evaluator._evaluate_case(case, "http://localhost")

        self.assertEqual(result[0], False)
        self.assertEqual(result[2:], (False, False))


if __name__ == "__main__":
    unittest.main()
