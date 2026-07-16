from __future__ import annotations

import argparse
import sys

from .cdragon import StaticData, champion_id, load_static_data
from .console import banner, configure_console, log
from .errlog import log_error, start_error_log_session
from .errors import LolRunesError
from .formatting import format_page, format_profile_options
from .lcu import LeagueClient
from .modes import map_id, role
from .watcher import AutoRuneWatcher, WatchConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lolrunes", description="Inspect and apply League rune pages from the CLI.")
    parser.add_argument("--refresh", action="store_true", help="Refresh cached CommunityDragon static data.")

    sub = parser.add_subparsers(dest="command", required=True)

    champs = sub.add_parser("champs", help="List known champion names.")
    champs.add_argument("--filter", default="", help="Filter by name substring.")

    show = sub.add_parser("show", help="Show recommended runes from the running League Client.")
    add_query_args(show)

    recommend = sub.add_parser("recommend", help="List all recommended rune pages for a champion and mode.")
    add_query_args(recommend)

    apply = sub.add_parser("apply", help="Update and activate one rune page in the running League Client.")
    add_query_args(apply)

    watch = sub.add_parser("watch", help="Watch champion select and bind recommended profiles to existing rune pages.")
    watch.add_argument("--lockfile", default=None, help="Path to League lockfile or install directory.")
    watch.add_argument("--poll", type=float, default=1.0, help="Polling interval in seconds.")
    watch.add_argument("--apply-on", choices=["lock", "select"], default="select", help="Apply after lock or after select intent.")
    watch.add_argument("--fallback-map", type=int, default=11, help="Map id to use if LCU does not expose a map yet.")
    watch.add_argument("--start-window", choices=["normal", "minimized", "hidden"], default="normal", help="Initial console window state on Windows.")
    watch.add_argument("--restore-on", choices=["client", "champ-select", "never"], default="client", help="Restore console when this event is detected.")
    watch.add_argument("--once", action="store_true", help="Run one watcher tick and exit. Useful for debugging.")

    return parser


def add_query_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("champion", help="Champion name, for example Ahri or Lee Sin.")
    parser.add_argument("--mode", default="classic", help="classic, ranked, normal, swiftplay, aram, or arena.")
    parser.add_argument("--role", default="none", help="Optional: top, jungle, middle, bottom, support, or none.")
    parser.add_argument("--lockfile", default=None, help="Path to League lockfile or install directory.")
    parser.add_argument("--name", default=None, help="Rune page name to create/use.")
    parser.add_argument("--pick", type=int, default=1, help="Recommendation index to apply for manual apply. Starts at 1.")


def main(argv: list[str] | None = None) -> int:
    configure_console()
    start_error_log_session()
    args = build_parser().parse_args(argv)
    try:
        if args.command == "watch":
            banner()
            log("Starting lolrunes watch mode.")
            log("Loading static data cache...")
            try:
                data = load_static_data(force_refresh=args.refresh)
            except Exception as exc:
                log_error("Static data unavailable.", exc)
                log(f"Static data unavailable: {type(exc).__name__}: {exc}")
                log("Continuing with champion and rune IDs only.", level="warn")
                data = StaticData(champions=[], perks=[], styles=[])
            watcher = AutoRuneWatcher(
                data,
                WatchConfig(
                    lockfile=args.lockfile,
                    poll_seconds=args.poll,
                    apply_on=args.apply_on,
                    fallback_map_id=args.fallback_map,
                    start_window=args.start_window,
                    restore_on=args.restore_on,
                ),
            )
            if args.once:
                watcher.tick()
                return 0
            watcher.run_forever()
            return 0

        data = load_static_data(force_refresh=args.refresh)

        if args.command == "champs":
            needle = args.filter.lower()
            names = [c["name"] for c in data.champions if c.get("id", -1) >= 0 and needle in c["name"].lower()]
            print("\n".join(sorted(names)))
            return 0

        champ_id = champion_id(data, args.champion)
        selected_map = map_id(args.mode)
        selected_role = role(args.role)
        page_name = args.name or f"Auto {args.champion} {args.mode}"

        client = LeagueClient.discover(args.lockfile)
        if args.command == "recommend":
            pages = client.recommended_pages(champ_id, selected_role, selected_map, page_name)
            print(format_profile_options(pages, data, use_color=True))
            for index, page in enumerate(pages, start=1):
                print()
                log(f"Recommendation #{index}", level="info")
                print(format_page(page, data, use_color=True))
            return 0

        pages = client.recommended_pages(champ_id, selected_role, selected_map, page_name)
        page_index = max(1, min(args.pick, len(pages))) - 1
        page = pages[page_index]

        if args.command == "show":
            print(format_page(page, data, use_color=True))
            return 0

        created = client.apply_page(page)
        print(format_page(page, data, use_color=True))
        log(f"Applied page id: {created.get('id', 'unknown')}", level="ok")
        return 0
    except (LolRunesError, ValueError) as exc:
        log_error("Command failed.", exc)
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
