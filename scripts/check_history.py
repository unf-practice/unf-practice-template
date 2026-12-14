#!/usr/bin/env python3
"""Проверка тега и истории коммитов учебного репозитория.

Использование:
    python scripts/check_history.py --tag sprint-1 --sprint 1
    python scripts/check_history.py --repo /path/to/repo --tag sprint-2 --sprint 2
    python scripts/check_history.py --tag sprint-2 --sprint 2 --strict

Проверяются:
- тег существует и является аннотированным;
- в срезе спринта не менее трёх коммитов;
- коммиты среза не все сделаны в одну неделю (предупреждение);
- коммит тега входит в ветку main (предупреждение).
"""
import argparse
import datetime
import subprocess
import sys
from pathlib import Path


def git(repo, *args):
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
    )
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "git завершился с ошибкой"
        raise RuntimeError(message)
    return result.stdout.strip()


def main():
    parser = argparse.ArgumentParser(description="Проверка тега и истории коммитов")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--tag", required=True)
    parser.add_argument("--sprint", type=int, required=True, choices=range(1, 5))
    parser.add_argument("--min-commits", type=int, default=3)
    parser.add_argument("--strict", action="store_true", help="считать предупреждения ошибками")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    errors, warnings = [], []

    try:
        object_type = git(repo, "cat-file", "-t", args.tag)
    except RuntimeError as exc:
        print(f"Тег: {args.tag}")
        print(f"\nОшибки:\n  - тег {args.tag} не найден ({exc})")
        print("\nИтог: ошибок 1, предупреждений 0")
        return 1

    if object_type != "tag":
        errors.append(f"тег {args.tag} должен быть аннотированным (git tag -a)")

    commit = git(repo, "rev-parse", f"{args.tag}^{{commit}}")
    range_spec = commit

    if args.sprint > 1:
        previous = f"sprint-{args.sprint - 1}"
        try:
            previous_commit = git(repo, "rev-parse", f"{previous}^{{commit}}")
            range_spec = f"{previous_commit}..{commit}"
        except RuntimeError:
            errors.append(f"не найден тег предыдущего спринта {previous}")

    log_range = range_spec
    try:
        count = int(git(repo, "rev-list", "--count", range_spec))
        if args.sprint == 1:
            # Первый коммит репозитория создаётся GitHub при копировании шаблона;
            # он не является работой студента и не учитывается.
            count = max(0, count - 1)
            root = git(repo, "rev-list", "--max-parents=0", commit).split()
            if root:
                log_range = f"{root[0]}..{commit}"
    except (RuntimeError, ValueError) as exc:
        count = 0
        errors.append(f"не удалось подсчитать коммиты среза ({exc})")

    if count < args.min_commits:
        errors.append(
            f"в срезе {args.tag} {count} коммит(ов), требуется не менее {args.min_commits}"
        )

    try:
        timestamps = [
            int(value)
            for value in git(repo, "log", "--format=%ct", log_range).split()
            if value.strip()
        ]
        weeks = {
            datetime.datetime.fromtimestamp(value, datetime.timezone.utc).isocalendar()[:2]
            for value in timestamps
        }
        if count >= args.min_commits and len(weeks) < 2:
            warnings.append(
                "все коммиты среза сделаны в одну неделю; рекомендуется распределять работу"
            )
    except (RuntimeError, ValueError):
        warnings.append("не удалось проверить распределение коммитов по неделям")

    main_ref = None
    for candidate in ("main", "origin/main"):
        try:
            git(repo, "rev-parse", "--verify", candidate)
            main_ref = candidate
            break
        except RuntimeError:
            continue

    if main_ref is None:
        warnings.append("не удалось найти ветку main для проверки принадлежности коммита")
    else:
        try:
            git(repo, "merge-base", "--is-ancestor", commit, main_ref)
        except RuntimeError:
            warnings.append("коммит тега не входит в ветку main")

    if args.strict:
        errors += warnings
        warnings = []

    print(f"Тег: {args.tag}")
    print(f"Коммит: {commit}")
    print(f"Коммитов в срезе: {count}")

    if errors:
        print("\nОшибки:")
        for error in errors:
            print(f"  - {error}")
    if warnings:
        print("\nПредупреждения:")
        for warning in warnings:
            print(f"  - {warning}")
    if not errors:
        print("\nИстория корректна.")

    print(f"\nИтог: ошибок {len(errors)}, предупреждений {len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
