from job_agent.schemas import SearchQuery
from job_agent.sources.sample import SampleJobSource
from job_agent.sources.tavily import build_queries


def test_sample_source_filters():
    src = SampleJobSource()
    jobs = src.find(SearchQuery(title="AI Engineer"))
    assert jobs and all(j.url.startswith("https://") for j in jobs)
    assert all(j.remote for j in src.find(SearchQuery(title="AI Engineer", remote_only=True)))
    assert src.find(SearchQuery(title="Underwater Basket Weaver")) == []


def test_sample_source_respects_limit_and_location():
    src = SampleJobSource()
    assert len(src.find(SearchQuery(title="Engineer", limit=2))) <= 2
    chi = src.find(SearchQuery(title="Data Engineer", location="Chicago"))
    assert chi[0].company == "Graniteflow"  # on-site match first; remote roles also qualify


def test_build_queries_include_title_and_remote():
    qs = build_queries(SearchQuery(title="ML Engineer", location="Berlin", remote_only=True))
    assert len(qs) == 2 and all("ML Engineer" in q and "remote" in q for q in qs)
