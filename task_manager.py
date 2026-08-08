import json
from pathlib import Path


TASK_FILE = Path(".ai/tasks.json")


def load_tasks():
    with open(TASK_FILE) as f:
        return json.load(f)


def save_tasks(data):
    TASK_FILE.parent.mkdir(exist_ok=True)

    with open(TASK_FILE, "w") as f:
        json.dump(data, f, indent=2)


def get_next_task():
    data = load_tasks()

    for task in data["tasks"]:
        if not task["verified"]:
            return task

    return None


def mark_verified(task_id):
    data = load_tasks()

    for task in data["tasks"]:
        if task["id"] == task_id:
            task["status"] = "done"
            task["verified"] = True

    save_tasks(data)