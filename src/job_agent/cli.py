"""`jobs` command-line interface."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from job_agent.config import get_settings
from job_agent.errors import JobAgentError
from job_agent.schemas import ApplicationOut, ApplicationStatus, SearchQuery


def _row(a: ApplicationOut) -> str:
    score = a.match.score if a.match else 0
    return f"#{a.id:<4} {score:>3}%  {a.status.value:<9} {a.job.title} @ {a.job.company}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="jobs", description="AI Job Application Agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    up = sub.add_parser("upload", help="Upload and parse a resume (PDF/TXT/MD)")
    up.add_argument("file", type=Path)

    sub.add_parser("resumes", help="List resumes")

    se = sub.add_parser("search", help="Find and score jobs")
    se.add_argument("--resume", type=int, required=True)
    se.add_argument("--title", required=True)
    se.add_argument("--location", default="")
    se.add_argument("--remote", action="store_true")
    se.add_argument("--limit", type=int, default=8)

    ls = sub.add_parser("list", help="List tracked applications")
    ls.add_argument("--status", choices=[s.value for s in ApplicationStatus])
    ls.add_argument("--min-score", type=int, default=0)

    for name, help_ in [
        ("prepare", "Generate tailored resume suggestions + cover letter"),
        ("approve", "Approve the drafted application (human sign-off)"),
        ("applied", "Mark an approved application as submitted by you"),
        ("skip", "Skip an application"),
        ("show", "Show an application in detail"),
    ]:
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("id", type=int)

    al = sub.add_parser("alerts", help="Manage job alerts")
    al_sub = al.add_subparsers(dest="alert_cmd", required=True)
    al_sub.add_parser("run", help="Run all saved searches and report new matches")
    al_sub.add_parser("list", help="List saved searches")
    add = al_sub.add_parser("add", help="Save a search")
    add.add_argument("--resume", type=int, required=True)
    add.add_argument("--title", required=True)
    add.add_argument("--location", default="")
    add.add_argument("--remote", action="store_true")
    add.add_argument("--min-score", type=int, default=60)

    args = p.parse_args(argv)
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    missing = settings.missing_credentials()
    if missing:
        print(f"Missing credentials: {', '.join(missing)} (see .env.example, or DEMO_MODE=true)")
        return 2

    from job_agent.factory import build_service

    svc = build_service(settings)
    try:
        if args.cmd == "upload":
            r = svc.add_resume(args.file.name, args.file.read_bytes())
            print(
                f"Resume #{r.id}: {r.profile.name or r.filename} — {len(r.profile.skills)} skills"
            )
        elif args.cmd == "resumes":
            for r in svc.list_resumes():
                print(f"#{r.id} {r.filename} ({r.profile.name})")
        elif args.cmd == "search":
            q = SearchQuery(
                title=args.title, location=args.location, remote_only=args.remote, limit=args.limit
            )
            for a in svc.search(args.resume, q):
                print(_row(a))
        elif args.cmd == "list":
            status = ApplicationStatus(args.status) if args.status else None
            for a in svc.list_applications(status=status, min_score=args.min_score):
                print(_row(a))
        elif args.cmd == "prepare":
            a = svc.prepare(args.id)
            print(f"{_row(a)}\n\nSubject: {a.cover_letter_subject}\n\n{a.cover_letter}")
        elif args.cmd == "approve":
            print(_row(svc.approve(args.id)))
        elif args.cmd == "applied":
            print(_row(svc.mark_applied(args.id)))
        elif args.cmd == "skip":
            print(_row(svc.skip(args.id)))
        elif args.cmd == "show":
            print(svc.get_application(args.id).model_dump_json(indent=2))
        elif args.cmd == "alerts":
            if args.alert_cmd == "run":
                res = svc.run_alerts()
                print(f"{res.searches_run} search(es) run, {len(res.new_matches)} new match(es)")
                for a in res.new_matches:
                    print(_row(a))
            elif args.alert_cmd == "list":
                for s in svc.list_saved_searches():
                    print(
                        f"#{s.id} resume={s.resume_id} '{s.title}' {s.location} min={s.min_score}"
                    )
            else:
                q = SearchQuery(title=args.title, location=args.location, remote_only=args.remote)
                s = svc.create_saved_search(args.resume, q, args.min_score)
                print(f"Saved search #{s.id}")
    except JobAgentError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
