#!/usr/bin/env python3
"""Проверка структуры и содержания репозитория учебной практики.

Использование:
    python scripts/validate.py --sprint 1
    python scripts/validate.py --root /path/to/repo --sprint 4
    python scripts/validate.py --sprint 4 --strict

Проверка не заменяет содержательную оценку преподавателем: она выявляет
формальные нарушения, которые можно проверить автоматически.
"""
import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_FILE_MB = 50
MIN_QUESTIONS = 12
MIN_TASKS = 5
MIN_TESTS = 8
MIN_NEGATIVE_TESTS = 3

REQUIRED = {
    1: [
        ("01_Устав", ["ustav.md"], []),
        ("02_Интервью", ["log.md"], ["screenshots/*.png", "screenshots/*.jpg", "screenshots/*.jpeg"]),
        ("03_As-Is", ["process.bpmn", "process.png"], []),
    ],
    2: [
        ("04_Gap", ["gap.md"], []),
        ("05_To-Be", ["process.bpmn", "process.png"], []),
        ("06_ТЗ", ["user-stories.md"], []),
        ("07_Схема", ["schema.md"], ["schema.png", "schema.svg"]),
    ],
    3: [
        ("08_Расширение", ["README.md"], []),
        ("09_Листинги", ["listing.bsl"], []),
        ("10_Демо", ["README.md"], []),
    ],
    4: [
        ("11_Тесты", ["test-cases.md"], []),
        ("12_UAT", ["protocol.md"], ["screenshots/*.png", "screenshots/*.jpg", "screenshots/*.jpeg"]),
        ("13_Руководство", ["guide.md", "guide.pdf"], []),
        ("14_Эффект", ["calculation.md", "effect.csv"], []),
        ("15_Рефлексия", ["README.md"], []),
    ],
}

CARD_FIELDS = ["ФИО", "Группа", "Тема", "Демонстрация"]
PLACEHOLDERS = ("TODO", "ЗАГЛУШКА", "FIXME")
SHA256_RE = re.compile(r"\b[0-9a-fA-F]{64}\b")
TECH_QUESTION = re.compile(
    r"(?i)(1[сc]|метадан|регистр|конфигурац|платформ|язык[ае]?\s+запрос|обработчик|реквизит)"
)


def read_text(path):
    return path.read_text(encoding="utf-8", errors="replace")


def norm(text):
    return text.lower().replace("ё", "е")


def card_problems(root, sprint):
    errors, warnings = [], []
    readme = root / "README.md"
    if not readme.exists():
        return ["нет README.md в корне"], warnings
    text = read_text(readme)
    for field in CARD_FIELDS:
        if field == "Демонстрация" and sprint < 3:
            continue
        pattern = rf"^\s*\*{{0,2}}\s*{re.escape(field)}\s*\*{{0,2}}\s*:\s*\*{{0,2}}\s*(.+)$"
        match = re.search(pattern, text, re.M)
        if not match:
            errors.append(f"в README.md нет поля «{field}»")
            continue
        value = match.group(1).strip()
        if not value or (value.startswith("<") and value.endswith(">")):
            errors.append(f"поле «{field}» не заполнено")
        elif field == "Демонстрация" and not value.startswith("http"):
            errors.append("поле «Демонстрация» должно содержать ссылку http(s)")
    if "статус спринтов" not in norm(text):
        warnings.append("в README.md нет раздела «Статус спринтов»")
    return errors, warnings


def artifact_problems(root, sprint):
    errors = []
    for number in range(1, sprint + 1):
        for folder, files, alternatives in REQUIRED.get(number, []):
            directory = root / folder
            if not directory.is_dir():
                errors.append(f"нет каталога {folder}/")
                continue
            for name in files:
                path = directory / name
                if not path.exists():
                    errors.append(f"нет файла {folder}/{name}")
                elif path.is_file() and path.stat().st_size == 0:
                    errors.append(f"файл {folder}/{name} пуст")
            if alternatives and not any(any(directory.glob(item)) for item in alternatives):
                names = ", ".join(alternatives)
                errors.append(f"нет ни одного из файлов {folder}/{{{names}}}")
    return errors


def bpmn_problems(root):
    errors, warnings = [], []
    for folder in ("03_As-Is", "05_To-Be"):
        path = root / folder / "process.bpmn"
        if not path.exists():
            continue
        try:
            tree = ET.parse(path)
        except ET.ParseError as exc:
            errors.append(f"{folder}/process.bpmn: некорректный XML ({exc})")
            continue
        counts = {}
        for element in tree.iter():
            name = element.tag.rsplit("}", 1)[-1]
            counts[name] = counts.get(name, 0) + 1
        if counts.get("startEvent", 0) < 1:
            errors.append(f"{folder}/process.bpmn: нет начального события")
        if counts.get("endEvent", 0) < 1:
            errors.append(f"{folder}/process.bpmn: нет конечного события")
        tasks = sum(value for key, value in counts.items() if key.lower().endswith("task"))
        if tasks < MIN_TASKS:
            errors.append(f"{folder}/process.bpmn: задач {tasks}, требуется не менее {MIN_TASKS}")
        lanes = counts.get("lane", 0)
        participants = counts.get("participant", 0)
        if lanes == 0 and participants == 0:
            errors.append(f"{folder}/process.bpmn: не найдены дорожки или пулы")
        elif lanes < 2:
            warnings.append(f"{folder}/process.bpmn: менее двух дорожек")
        gateways = sum(value for key, value in counts.items() if key.lower().endswith("gateway"))
        if gateways == 0:
            warnings.append(f"{folder}/process.bpmn: не найдено ни одного шлюза")
    return errors, warnings


def listing_problems(root):
    errors = []
    path = root / "09_Листинги" / "listing.bsl"
    if path.exists():
        text = read_text(path)
        if not text.strip():
            errors.append("09_Листинги/listing.bsl пуст")
        for marker in PLACEHOLDERS:
            if marker in text:
                errors.append(f"09_Листинги/listing.bsl содержит {marker}")
    return errors


def extension_problems(root):
    errors = []
    directory = root / "08_Расширение"
    if not directory.is_dir():
        return errors
    source = directory / "src"
    if not source.is_dir() or not any(item.name != ".gitkeep" for item in source.iterdir()):
        errors.append("08_Расширение/src/ пуст: нужны исходники EDT")
    return errors


def demo_problems(root):
    path = root / "10_Демо" / "README.md"
    if path.exists() and "http" not in read_text(path):
        return ["10_Демо/README.md: нет ссылки на видео"]
    return []


def _load(root, rel):
    path = root / rel
    if not path.exists():
        return None
    return read_text(path)


def content_problems(root, sprint):
    errors, warnings = [], []

    def add(target, message):
        target.append(message)

    if sprint >= 1:
        ustav = _load(root, "01_Устав/ustav.md")
        if ustav is not None:
            low = norm(ustav)
            if "не входит" not in low:
                add(errors, "01_Устав/ustav.md: нет перечня «не входит в объём работ»")
            if "заказчик" not in low:
                add(errors, "01_Устав/ustav.md: не описана персона ИИ-заказчика")
            if "критери" not in low:
                add(errors, "01_Устав/ustav.md: не сформулированы критерии успеха")
            if "цель" not in low:
                add(warnings, "01_Устав/ustav.md: не найдена формулировка цели")
            if "ограничен" not in low:
                add(warnings, "01_Устав/ustav.md: не найдены ограничения проекта")

        log = _load(root, "02_Интервью/log.md")
        if log is not None:
            marks = len(re.findall(r"[?？]", log))
            labeled = len(re.findall(r"(?im)^\s*(?:\*\*)?\s*вопрос", log))
            questions = max(marks, labeled)
            if questions < MIN_QUESTIONS:
                add(errors, f"02_Интервью/log.md: вопросов {questions}, требуется не менее {MIN_QUESTIONS}")
            low = norm(log)
            if "требован" not in low and not re.search(r"т-\d", log, re.I):
                add(errors, "02_Интервью/log.md: нет итогового перечня требований")
            stages = len(re.findall(r"(?i)этап\s*[1-4]", log))
            if stages < 4:
                add(warnings, f"02_Интервью/log.md: размечено этапов {stages}, ожидается 4")
            for number, line in enumerate(log.splitlines(), 1):
                if "?" in line and TECH_QUESTION.search(line):
                    add(warnings, f"02_Интервью/log.md:{number}: похоже на технический вопрос")

    if sprint >= 2:
        gap = _load(root, "04_Gap/gap.md")
        if gap is not None:
            low = norm(gap)
            rows = len(re.findall(r"т-\d", gap, re.I))
            if rows < 3:
                add(errors, f"04_Gap/gap.md: требований {rows}, требуется не менее 3")
            if "закрыто" not in low:
                add(errors, "04_Gap/gap.md: нет результата проверки («закрыто»)")
            if "частично" not in low and "не закрыто" not in low:
                add(errors, "04_Gap/gap.md: нет частичных или незакрытых разрывов")
            if "расширен" not in low:
                add(errors, "04_Gap/gap.md: не обосновано применение расширения")
            if "трудоемк" not in low:
                add(warnings, "04_Gap/gap.md: не указана трудоёмкость")

        stories = _load(root, "06_ТЗ/user-stories.md")
        if stories is not None:
            low = norm(stories)
            us = len(re.findall(r"us-\d", low))
            ac = len(re.findall(r"ac-\d", low))
            if us < 3:
                add(errors, f"06_ТЗ/user-stories.md: историй {us}, требуется не менее 3")
            if ac < 3:
                add(errors, f"06_ТЗ/user-stories.md: критериев {ac}, требуется не менее 3")
            if "негативн" not in low:
                add(errors, "06_ТЗ/user-stories.md: нет негативного сценария")
            if low.count("я хочу") < 3:
                add(errors, "06_ТЗ/user-stories.md: менее трёх историй в формате «я хочу»")
            if "требован" not in low:
                add(warnings, "06_ТЗ/user-stories.md: не указаны требования-источники")
            if "invest" not in low:
                add(warnings, "06_ТЗ/user-stories.md: нет проверки по INVEST")

        schema = _load(root, "07_Схема/schema.md")
        if schema is not None:
            low = norm(schema)
            if "расширен" not in low:
                add(errors, "07_Схема/schema.md: не описано расширение конфигурации")
            if "встраиван" not in low and "подписк" not in low and "обработчик" not in low:
                add(errors, "07_Схема/schema.md: не указаны точки встраивания")
            if not re.search(r"т-\d", low):
                add(errors, "07_Схема/schema.md: объекты не связаны с требованиями")
            if "реквизит" not in low and "регистр" not in low:
                add(errors, "07_Схема/schema.md: не описан состав объектов")

    if sprint >= 3:
        extension = _load(root, "08_Расширение/README.md")
        if extension is not None:
            low = norm(extension)
            if "http" not in low:
                add(errors, "08_Расширение/README.md: нет ссылки на Release с .cfe")
            if not SHA256_RE.search(extension):
                add(errors, "08_Расширение/README.md: нет контрольной суммы SHA-256 (64 hex-символа)")
            if "платформ" not in low:
                add(warnings, "08_Расширение/README.md: не указана версия платформы")
            if "конфигурац" not in low:
                add(warnings, "08_Расширение/README.md: не указана версия конфигурации")

        listing = _load(root, "09_Листинги/listing.bsl")
        if listing is not None:
            low = norm(listing)
            if "процедура" not in low and "функция" not in low:
                add(errors, "09_Листинги/listing.bsl: не найдено ни одной процедуры или функции")
            if "конецпроцедуры" not in low and "конецфункции" not in low:
                add(errors, "09_Листинги/listing.bsl: не найдено завершение процедуры или функции")
            if len([line for line in listing.splitlines() if line.strip()]) < 10:
                add(warnings, "09_Листинги/listing.bsl: слишком короткий листинг")

    if sprint >= 4:
        tests = _load(root, "11_Тесты/test-cases.md")
        if tests is not None:
            low = norm(tests)
            cases = len(re.findall(r"tc-\d", low))
            negative = low.count("негативн")
            if cases < MIN_TESTS:
                add(errors, f"11_Тесты/test-cases.md: кейсов {cases}, требуется не менее {MIN_TESTS}")
            if negative < MIN_NEGATIVE_TESTS:
                add(errors, f"11_Тесты/test-cases.md: негативных кейсов {negative}, требуется не менее {MIN_NEGATIVE_TESTS}")
            if "ожидаем" not in low:
                add(errors, "11_Тесты/test-cases.md: не указан ожидаемый результат")
            if "фактическ" not in low:
                add(errors, "11_Тесты/test-cases.md: не указан фактический результат")
            if "критери" not in low:
                add(errors, "11_Тесты/test-cases.md: кейсы не связаны с критериями приёмки")
            if "ac-" not in low:
                add(warnings, "11_Тесты/test-cases.md: не найдены ссылки на критерии AC-N")

        uat = _load(root, "12_UAT/protocol.md")
        if uat is not None:
            low = norm(uat)
            if "принято" not in low:
                add(errors, "12_UAT/protocol.md: нет вердикта «ПРИНЯТО» или «НЕ ПРИНЯТО»")
            if "замечан" not in low:
                add(warnings, "12_UAT/protocol.md: не перечислены замечания")
            if not re.search(r"т-\d", low):
                add(errors, "12_UAT/protocol.md: нет соответствия требованиям")
            if "дата" not in low or ("модель" not in low and "персона" not in low):
                add(warnings, "12_UAT/protocol.md: не указаны дата и модель ИИ-заказчика")

        guide = _load(root, "13_Руководство/guide.md")
        if guide is not None:
            low = norm(guide)
            if "ограничен" not in low:
                add(errors, "13_Руководство/guide.md: не описаны ограничения решения")
            if "назначен" not in low:
                add(warnings, "13_Руководство/guide.md: не описано назначение")

        calc = _load(root, "14_Эффект/calculation.md")
        if calc is not None:
            low = norm(calc)
            if "измерено" not in low:
                add(errors, "14_Эффект/calculation.md: нет измеренных величин")
            if "расчетно" not in low:
                add(errors, "14_Эффект/calculation.md: нет расчётных величин")
            if "окупаемост" not in low:
                add(errors, "14_Эффект/calculation.md: не рассчитан срок окупаемости")
            if "чувствительност" not in low:
                add(errors, "14_Эффект/calculation.md: нет анализа чувствительности")
            if "стоимость разработки" not in low and "затрат" not in low:
                add(warnings, "14_Эффект/calculation.md: не указана стоимость разработки")

        effect = root / "14_Эффект/effect.csv"
        if effect.exists():
            lines = [line for line in read_text(effect).splitlines() if line.strip()]
            if len(lines) < 2:
                add(errors, "14_Эффект/effect.csv: нет данных")
            elif ";" not in lines[0] and "," not in lines[0]:
                add(warnings, "14_Эффект/effect.csv: не найден разделитель ; или ,")

        reflection = _load(root, "15_Рефлексия/README.md")
        if reflection is not None:
            low = norm(reflection)
            if "роль" not in low:
                add(errors, "15_Рефлексия/README.md: не разграничены роли")
            if "затруднен" not in low:
                add(errors, "15_Рефлексия/README.md: не описаны затруднения")
            if not re.search(r"\bии\b|искусственн", low):
                add(errors, "15_Рефлексия/README.md: нет оценки взаимодействия с ИИ")
            if "вывод" not in low:
                add(warnings, "15_Рефлексия/README.md: не сформулированы выводы")

    return errors, warnings


def hygiene(root, sprint):
    errors, warnings = [], []
    for path in root.rglob("*"):
        if not path.is_file() or ".git" in path.parts:
            continue
        size_mb = path.stat().st_size / (1024 * 1024)
        if size_mb > MAX_FILE_MB:
            errors.append(f"{path.relative_to(root)}: {size_mb:.1f} МБ, больше {MAX_FILE_MB} МБ")
        suffix = path.suffix.lower()
        if suffix in (".cfe", ".mp4", ".mov"):
            message = f"{path.relative_to(root)}: бинарный файл должен быть вне репозитория"
            if sprint >= 3:
                errors.append(message)
            else:
                warnings.append(message)
        elif suffix in (".dt", ".cf", ".cfu"):
            warnings.append(f"{path.relative_to(root)}: служебный бинарный файл в репозитории")
    return errors, warnings


def main():
    parser = argparse.ArgumentParser(description="Проверка репозитория учебной практики")
    parser.add_argument("--root", default=".")
    parser.add_argument("--sprint", type=int, default=0, choices=range(0, 5))
    parser.add_argument("--strict", action="store_true", help="считать предупреждения ошибками")
    args = parser.parse_args()
    root = Path(args.root).resolve()

    errors, warnings = [], []

    card_errors, card_warnings = card_problems(root, args.sprint)
    errors += card_errors
    warnings += card_warnings

    if args.sprint > 0:
        errors += artifact_problems(root, args.sprint)
        bpmn_errors, bpmn_warnings = bpmn_problems(root)
        errors += bpmn_errors
        warnings += bpmn_warnings
        errors += listing_problems(root)
        content_errors, content_warnings = content_problems(root, args.sprint)
        errors += content_errors
        warnings += content_warnings

    if args.sprint >= 3:
        errors += extension_problems(root)
        errors += demo_problems(root)

    hygiene_errors, hygiene_warnings = hygiene(root, args.sprint)
    errors += hygiene_errors
    warnings += hygiene_warnings

    if args.strict:
        errors += warnings
        warnings = []

    print(f"Репозиторий: {root}")
    print(f"Спринт: {args.sprint if args.sprint else 'гигиена'}")

    if errors:
        print("\nОшибки:")
        for error in errors:
            print(f"  - {error}")
    if warnings:
        print("\nПредупреждения:")
        for warning in warnings:
            print(f"  - {warning}")
    if not errors:
        print("\nСтруктура и содержание корректны.")

    print(f"\nИтог: ошибок {len(errors)}, предупреждений {len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
