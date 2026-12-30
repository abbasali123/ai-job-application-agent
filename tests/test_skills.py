from job_agent.skills import match_skills, normalize


def test_aliases_normalize():
    assert normalize("K8s") == normalize("Kubernetes")
    assert normalize("Postgres") == normalize("PostgreSQL")


def test_match_uses_skill_list_and_resume_text():
    matched, missing = match_skills(
        ["Python", "Kubernetes", "Terraform"],
        ["python"],
        "Deployed services on k8s with helm.",
    )
    assert set(matched) == {"Python", "Kubernetes"}
    assert missing == ["Terraform"]


def test_whole_word_only():
    matched, missing = match_skills(["Go"], [], "Wrote a lot of Django and mongodb code.")
    assert matched == [] and missing == ["Go"]


def test_empty_required():
    assert match_skills([], ["Python"], "x") == ([], [])
