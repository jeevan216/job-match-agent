import pytest

import evaluate
from tests.fake_gemini import FakeGemini, GeminiError, assessment

NAMES = ["01.txt", "02.txt", "03.txt"]
MINE = {
    "01.txt": {"verdict": "apply", "reason": "Good fit"},
    "02.txt": {"verdict": "skip", "reason": "Far from home at SecretCorp"},
    "03.txt": {"verdict": "apply", "reason": "Good fit"},
}
GOOD = [[assessment()], "Apply."]


@pytest.fixture
def root(tmp_path):
    (tmp_path / "postings").mkdir()
    for name in NAMES:
        (tmp_path / "postings" / name).write_text("Python intern", encoding="utf-8")
    return tmp_path


@pytest.fixture
def run(conn, root, profile):
    conn.execute(evaluate.RUNS_TABLE)
    return lambda *replies: evaluate.run_set(
        conn, "before", NAMES, root, profile, FakeGemini(*replies), pause=0)


def test_scores_and_report(run, conn, root):
    assert run(*GOOD, *GOOD, "I am not sure.")
    summary = evaluate.summarise(evaluate.load_runs(conn, "before"), MINE)
    assert (summary["matches"], summary["always_apply"], summary["stopped"]) == (1, 2, 1)
    evaluate.write_reports(conn, MINE, root)
    results = (root / "results.md").read_text(encoding="utf-8")
    assert "match mine: 1 of 3" in results
    assert "02.txt: mine skip, agent apply" in results
    assert "SecretCorp" not in results
    assert "SecretCorp" in (root / "eval_disagreements.md").read_text(encoding="utf-8")


def test_stops_at_the_limit_and_continues_later(run, conn):
    assert not run(*GOOD, GeminiError(429))
    assert evaluate.finished_files(conn, "before") == {"01.txt"}
    assert run(*GOOD, *GOOD)  # only the two that are left
    assert evaluate.finished_files(conn, "before") == set(NAMES)
    assert run()  # nothing left to do, so Gemini is not called


def test_my_verdicts_are_checked(tmp_path, root):
    path = tmp_path / "my_verdicts.csv"
    path.write_text("file,verdict,reason\n01.txt,maybe,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="01.txt: verdict must be"):
        evaluate.read_my_verdicts(path)
    with pytest.raises(ValueError, match="No verdict .* 03.txt"):
        evaluate.check_files(root, NAMES, {k: MINE[k] for k in NAMES[:2]})
    with pytest.raises(ValueError, match="Missing from postings/: 04.txt"):
        evaluate.check_files(root, ["04.txt"], MINE)
