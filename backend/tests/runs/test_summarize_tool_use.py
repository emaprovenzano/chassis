from chassis.runs.tail import summarize_tool_use


def test_a_todo_write_shows_the_item_in_progress() -> None:
    todos = [
        {"content": "Reproduce", "status": "completed", "activeForm": "Reproducing"},
        {"content": "Fix it", "status": "in_progress", "activeForm": "Fixing it"},
        {"content": "Test", "status": "pending", "activeForm": "Testing"},
    ]
    assert summarize_tool_use("TodoWrite", {"todos": todos}) == "Fixing it"


def test_a_todo_write_without_an_item_in_progress_shows_its_name() -> None:
    assert summarize_tool_use("TodoWrite", {"todos": []}) == "TodoWrite"


def test_a_tool_shows_its_name_and_one_short_argument() -> None:
    assert summarize_tool_use("Bash", {"command": "uv run pytest -q"}) == "Bash: uv run pytest -q"
    assert summarize_tool_use("Read", {"file_path": "src/a.py"}) == "Read: src/a.py"
    assert summarize_tool_use("Grep", {"pattern": "redirect", "path": "src"}) == "Grep: redirect"


def test_an_unknown_input_is_never_printed_as_json() -> None:
    assert summarize_tool_use("Weird", {"a": {"b": 1}}) == "Weird"
