import argparse
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

EVAL_SET = Path(__file__).parent / "tests" / "eval_set.json"
REFUSAL_MARKERS = (
    "məlumat yoxdur",
    "məlumat verilməyib",
    "kontekstdə yoxdur",
    "qeydlərdə yoxdur",
    "qeydlərdə bu barədə",
    "əhatə olunmayıb",
    "əhatə etmir",
    "deyə bilmərəm",
    "cavab verə bilmərəm",
    "kifayət qədər məlumat",
    "not in the context",
)


def _ask_api(api_url: str, question: str, source_filter: str | None) -> dict:
    body = json.dumps(
        {"question": question, "filter": source_filter},
        ensure_ascii=False,
    ).encode("utf-8")
    request = Request(
        f"{api_url.rstrip('/')}/ask",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=120) as response:
        return json.load(response)


def _evaluate_case(
    case: dict, api_url: str | None
) -> tuple[bool, list[str], bool, bool]:
    try:
        if api_url:
            result = _ask_api(api_url, case["question"], case.get("filter"))
        else:
            from api import answer_question

            result = answer_question(case["question"], case.get("filter"))
    except (HTTPError, URLError, OSError, RuntimeError, ValueError) as exc:
        return False, [f"request failed ({type(exc).__name__})"], False, False
    except Exception as exc:
        return False, [f"request failed ({type(exc).__name__})"], False, False

    answer = str(result.get("answer", "")).casefold()
    source_text = " ".join(str(source) for source in result.get("sources", []))
    failures = []
    source_hit = False
    answer_grounded = False

    if case.get("expect_refusal"):
        if not any(marker in answer for marker in REFUSAL_MARKERS):
            failures.append("no refusal marker")
    else:
        expected_source = case.get("expected_source", "").casefold()
        source_hit = bool(expected_source) and expected_source in source_text.casefold()
        if not source_hit:
            failures.append("expected source missing")
        expected_terms = case.get("expected_answer_terms", [])
        answer_grounded = bool(expected_terms) and all(
            term.casefold() in answer for term in expected_terms
        )
        if not answer_grounded:
            failures.append("expected answer terms missing")
    return not failures, failures, source_hit, answer_grounded


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate NotesCore retrieval and grounded/refusal behavior."
    )
    parser.add_argument(
        "--api-url",
        help="Evaluate a running API instead of calling the vector store/Gemini directly.",
    )
    args = parser.parse_args()

    with EVAL_SET.open(encoding="utf-8") as file:
        cases = json.load(file)["cases"]
    grounded = [case for case in cases if not case.get("expect_refusal")]
    refusals = [case for case in cases if case.get("expect_refusal")]
    passed = 0
    source_hits = 0
    grounded_terms = 0
    refusals_passed = 0

    for case in cases:
        case_passed, failures, source_hit, answer_grounded = _evaluate_case(
            case, args.api_url
        )
        if case_passed:
            passed += 1
        if not case.get("expect_refusal"):
            if source_hit:
                source_hits += 1
            if answer_grounded:
                grounded_terms += 1
        elif case_passed:
            refusals_passed += 1
        if failures:
            print(f"FAIL {case['id']}: {', '.join(failures)}")

    print(
        f"Cases: {passed}/{len(cases)} passed | "
        f"source hit: {source_hits}/{len(grounded)} | "
        f"grounded answer terms: {grounded_terms}/{len(grounded)} | "
        f"refusal: {refusals_passed}/{len(refusals)}"
    )
    print("Groundedness and refusal checks use lexical heuristics, not human review.")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
