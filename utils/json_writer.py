import json
from pathlib import Path


def load_json(file_path):
    file_path = Path(file_path)

    if not file_path.exists():
        return []

    with open(file_path, "r", encoding="utf-8") as file:
        try:
            return json.load(file)
        except json.JSONDecodeError:
            return []


def save_json(file_path, data):
    file_path = Path(file_path)

    with open(file_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


def append_json(file_path, item):
    data = load_json(file_path)
    data.append(item)
    save_json(file_path, data)