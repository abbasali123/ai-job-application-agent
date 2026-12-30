"""Streamlit front end: resume -> search & matches -> approval tracker -> alerts."""

from __future__ import annotations

import streamlit as st

from job_agent.config import get_settings
from job_agent.errors import JobAgentError
from job_agent.factory import build_service
from job_agent.schemas import ApplicationOut, ApplicationStatus, SearchQuery

st.set_page_config(page_title="AI Job Application Agent", page_icon="💼", layout="wide")

S = ApplicationStatus
BOARD = [S.FOUND, S.DRAFTED, S.APPROVED, S.APPLIED, S.INTERVIEW, S.OFFER]
ICON = {
    S.FOUND: "🔎", S.DRAFTED: "📝", S.APPROVED: "✅", S.APPLIED: "📨",
    S.INTERVIEW: "🎤", S.OFFER: "🎉", S.CLOSED: "🔒", S.SKIPPED: "⏭️",
}  # fmt: skip


@st.cache_resource(show_spinner=False)
def get_service():
    return build_service(get_settings())


def score_color(score: int) -> str:
    return "green" if score >= 75 else "orange" if score >= 50 else "red"


def render_match(a: ApplicationOut) -> None:
    m = a.match
    if not m:
        return
    c1, c2, c3 = st.columns(3)
    c1.metric("Match score", f"{m.score}%")
    c2.metric("Skill coverage", f"{m.skill_coverage}%")
    c3.metric("Experience fit", f"{m.fit}%")
    left, right = st.columns(2)
    left.markdown("**✅ Matched skills**")
    left.write(", ".join(m.matched_skills) or "—")
    right.markdown("**❌ Missing skills**")
    right.write(", ".join(m.missing_skills) or "None 🎉")
    if m.rationale:
        st.caption(m.rationale)
    for s in m.strengths:
        st.markdown(f"- 💪 {s}")
    for g in m.gaps:
        st.markdown(f"- ⚠️ {g}")


def main() -> None:
    settings = get_settings()
    st.title("💼 AI Job Application Agent")
    st.caption("Upload a resume → find & score jobs → tailor materials → you approve → you apply.")

    missing = settings.missing_credentials()
    if missing:
        st.error(f"Missing credentials: {', '.join(missing)}. Copy `.env.example` to `.env`.")
        st.stop()
    if settings.demo_mode:
        st.info("🧪 **Demo mode** — offline sample data and a stand-in model. No API keys used.")
    svc = get_service()

    resumes = svc.list_resumes()
    with st.sidebar:
        st.header("Active resume")
        if resumes:
            ids = [r.id for r in resumes]
            rid = st.selectbox(
                "Resume",
                ids,
                format_func=lambda i: next(
                    f"{r.profile.name or r.filename} (#{r.id})" for r in resumes if r.id == i
                ),
            )
        else:
            rid = None
            st.caption("No resume yet — upload one in the Resume tab.")
        st.divider()
        st.caption(f"Min score for alerts/highlights: {settings.min_match_score}")
        st.caption("The agent never submits an application for you.")

    t_resume, t_search, t_track, t_alerts = st.tabs(
        ["📄 Resume", "🔎 Search & Matches", "📋 Tracker", "🔔 Alerts"]
    )

    with t_resume:
        up = st.file_uploader("Upload resume (PDF, TXT or MD)", type=["pdf", "txt", "md"])
        if up and st.button("Parse resume", type="primary"):
            try:
                with st.spinner("Parsing resume…"):
                    r = svc.add_resume(up.name, up.getvalue())
                st.success(f"Saved resume #{r.id}")
                st.rerun()
            except JobAgentError as exc:
                st.error(str(exc))
        if rid:
            r = next(x for x in resumes if x.id == rid)
            p = r.profile
            st.subheader(p.name or r.filename)
            st.write(p.headline)
            st.metric("Years of experience", f"{p.years_experience:g}")
            st.markdown("**Skills**  \n" + (", ".join(f"`{s}`" for s in p.skills) or "—"))
            for e in p.experience:
                st.markdown(f"- **{e.title}** {('· ' + e.company) if e.company else ''}")
            if st.button("🗑️ Delete resume and all its data"):
                svc.delete_resume(rid)
                st.rerun()

    with t_search:
        if not rid:
            st.info("Upload a resume first.")
        else:
            c1, c2, c3, c4 = st.columns([3, 2, 1, 1])
            title = c1.text_input("Job title", "AI Engineer")
            location = c2.text_input("Location", "")
            remote = c3.checkbox("Remote only")
            limit = c4.number_input("Max", 1, 30, 8)
            if st.button("Search jobs", type="primary"):
                try:
                    with st.spinner("Searching, extracting and scoring jobs…"):
                        svc.search(
                            rid,
                            SearchQuery(
                                title=title, location=location, remote_only=remote, limit=int(limit)
                            ),
                        )
                except JobAgentError as exc:
                    st.error(str(exc))
            apps = svc.list_applications(resume_id=rid, status=S.FOUND)
            apps += svc.list_applications(resume_id=rid, status=S.SKIPPED)
            apps.sort(key=lambda a: a.match.score if a.match else 0, reverse=True)
            if not apps:
                st.caption("No new matches yet. Run a search.")
            for a in apps:
                score = a.match.score if a.match else 0
                with st.expander(
                    f"{ICON[a.status]} :{score_color(score)}[{score}%] · {a.job.title} — "
                    f"{a.job.company} · {a.job.location or 'n/a'}"
                ):
                    st.markdown(f"[Open posting]({a.job.url})")
                    render_match(a)
                    b1, b2 = st.columns(2)
                    if a.status == S.FOUND and b1.button("✍️ Prepare materials", key=f"p{a.id}"):
                        with st.spinner("Tailoring resume and drafting cover letter…"):
                            svc.prepare(a.id)
                        st.rerun()
                    if a.status == S.FOUND and b2.button("Skip", key=f"s{a.id}"):
                        svc.skip(a.id)
                        st.rerun()
                    if a.status == S.SKIPPED and b1.button("Restore", key=f"r{a.id}"):
                        svc.transition(a.id, S.FOUND)
                        st.rerun()

    with t_track:
        if not rid:
            st.info("Upload a resume first.")
        else:
            all_apps = svc.list_applications(resume_id=rid)
            cols = st.columns(len(BOARD))
            for col, status in zip(cols, BOARD, strict=True):
                col.metric(
                    f"{ICON[status]} {status.value.title()}",
                    sum(1 for a in all_apps if a.status == status),
                )
            active = [a for a in all_apps if a.status not in {S.FOUND, S.SKIPPED}]
            if not active:
                st.caption("Nothing tracked yet — prepare materials for a match first.")
            for a in active:
                score = a.match.score if a.match else 0
                with st.expander(
                    f"{ICON[a.status]} **{a.status.value.upper()}** · {a.job.title} — "
                    f"{a.job.company} ({score}%)",
                    expanded=a.status in {S.DRAFTED, S.APPROVED},
                ):
                    render_application(svc, a)

    with t_alerts:
        if not rid:
            st.info("Upload a resume first.")
        else:
            st.caption(
                "Saved searches re-run on demand (or via cron: `jobs alerts run`) and "
                "report only NEW jobs above your score threshold."
            )
            c1, c2, c3, c4 = st.columns([3, 2, 1, 2])
            at = c1.text_input("Alert title", key="at")
            al = c2.text_input("Location", key="al")
            ar = c3.checkbox("Remote", key="ar")
            am = c4.slider("Min score", 0, 100, settings.min_match_score, key="am")
            if st.button("➕ Save alert") and at.strip():
                svc.create_saved_search(rid, SearchQuery(title=at, location=al, remote_only=ar), am)
                st.rerun()
            for s in svc.list_saved_searches(rid):
                d1, d2 = st.columns([8, 1])
                d1.write(
                    f"🔔 **{s.title}** · {s.location or 'anywhere'}"
                    f"{' · remote' if s.remote_only else ''} · ≥{s.min_score}% · "
                    f"last run: {s.last_run_at:%Y-%m-%d %H:%M}"
                    if s.last_run_at
                    else f"🔔 **{s.title}** · {s.location or 'anywhere'} · ≥{s.min_score}% "
                    "· never run"
                )
                if d2.button("🗑️", key=f"d{s.id}"):
                    svc.delete_saved_search(s.id)
                    st.rerun()
            if st.button("▶️ Run alerts now", type="primary"):
                with st.spinner("Running saved searches…"):
                    res = svc.run_alerts()
                st.success(
                    f"{res.searches_run} search(es) run · {len(res.new_matches)} new match(es)"
                )
                for a in res.new_matches:
                    st.write(
                        f"**{a.match.score if a.match else 0}%** — {a.job.title} @ "
                        f"{a.job.company} ([link]({a.job.url}))"
                    )


def render_application(svc, a: ApplicationOut) -> None:
    st.markdown(f"[Open posting]({a.job.url})")
    render_match(a)
    if a.suggestions:
        st.markdown("#### 🛠️ Tailored resume suggestions")
        if a.suggestions.summary_rewrite:
            st.info(a.suggestions.summary_rewrite)
        for s in a.suggestions.suggestions:
            st.markdown(f"- **{s.section}:** {s.suggestion}  \n  _{s.reason}_")
        if a.suggestions.keywords_to_emphasize:
            st.markdown(
                "**Emphasize:** " + ", ".join(f"`{k}`" for k in a.suggestions.keywords_to_emphasize)
            )

    editable = a.status in {S.DRAFTED, S.APPROVED}
    if a.cover_letter:
        st.markdown("#### ✉️ Cover letter")
        subject = st.text_input(
            "Subject", a.cover_letter_subject, key=f"sub{a.id}", disabled=not editable
        )
        body = st.text_area(
            "Body", a.cover_letter, height=280, key=f"body{a.id}", disabled=not editable
        )
        changed = subject != a.cover_letter_subject or body != a.cover_letter
        if editable and changed and st.button("💾 Save edits (resets approval)", key=f"save{a.id}"):
            svc.update_cover_letter(a.id, subject, body)
            st.rerun()

    st.markdown("#### 🚦 Human approval")
    c1, c2, c3 = st.columns(3)
    try:
        if a.status == S.DRAFTED and c1.button("✅ Approve", key=f"ap{a.id}", type="primary"):
            svc.approve(a.id)
            st.rerun()
        if a.status == S.APPROVED:
            st.success("Approved. Submit it yourself on the company site, then mark it applied.")
            if c1.button("📨 I applied", key=f"ia{a.id}", type="primary"):
                svc.mark_applied(a.id)
                st.rerun()
        nxt = {
            S.APPLIED: [S.INTERVIEW, S.CLOSED],
            S.INTERVIEW: [S.OFFER, S.CLOSED],
            S.OFFER: [S.CLOSED],
        }.get(a.status, [])
        for col, target in zip((c1, c2), nxt, strict=False):
            if col.button(f"→ {target.value.title()}", key=f"t{target}{a.id}"):
                svc.transition(a.id, target)
                st.rerun()
        if a.status in {S.DRAFTED, S.APPROVED} and c3.button("⏭️ Skip", key=f"sk{a.id}"):
            svc.skip(a.id)
            st.rerun()
    except JobAgentError as exc:
        st.error(str(exc))
    if a.events:
        with st.popover("🕓 History"):
            for e in a.events:
                st.write(
                    f"{e.at:%Y-%m-%d %H:%M} · {e.from_status or '—'} → **{e.to_status}** {e.note}"
                )


main()
