from datetime import date, timedelta


def tasks_url(project_id: str) -> str:
    return f"/api/v1/projects/{project_id}/tasks"


def create(client, ctx, headers=None, **fields):
    body = {"title": "Task", **fields}
    r = client.post(tasks_url(ctx["project"]["id"]), json=body, headers=headers or ctx["owner"])
    assert r.status_code == 201, r.text
    return r.json()


def test_create_and_get_task(client, workspace):
    task = create(client, workspace, title="Design login", priority="high", labels=[" UI ", "ui", "auth"])
    assert task["labels"] == ["ui", "auth"]
    assert client.get(f"/api/v1/tasks/{task['id']}", headers=workspace["owner"]).json()["priority"] == "high"


def test_viewer_cannot_create_tasks(client, workspace, add_member):
    viewer = add_member("viewer")
    r = client.post(tasks_url(workspace["project"]["id"]), json={"title": "x"}, headers=viewer)
    assert r.status_code == 403
    assert client.get(tasks_url(workspace["project"]["id"]), headers=viewer).status_code == 200


def test_assignee_must_be_member(client, workspace, make_user, add_member):
    outsider = make_user()
    r = client.post(
        tasks_url(workspace["project"]["id"]),
        json={"title": "x", "assignee_id": outsider["X-User-Id"]},
        headers=workspace["owner"],
    )
    assert r.status_code == 422
    member = add_member("member")
    assert create(client, workspace, assignee_id=member["X-User-Id"])["assignee_id"] == member["X-User-Id"]


def test_completing_sets_completed_at(client, workspace):
    task = create(client, workspace)
    done = client.patch(f"/api/v1/tasks/{task['id']}", json={"status": "done"}, headers=workspace["owner"]).json()
    assert done["completed_at"] is not None
    reopened = client.patch(f"/api/v1/tasks/{task['id']}", json={"status": "todo"}, headers=workspace["owner"]).json()
    assert reopened["completed_at"] is None


def test_filters_search_and_pagination(client, workspace):
    create(client, workspace, title="Fix checkout bug", priority="urgent", labels=["bug"])
    create(client, workspace, title="Write docs", priority="low", labels=["docs"])
    create(client, workspace, title="Checkout redesign", priority="medium", status="in_progress")
    h = workspace["owner"]
    pid = workspace["project"]["id"]

    assert client.get(tasks_url(pid), params={"q": "checkout"}, headers=h).json()["total"] == 2
    assert client.get(tasks_url(pid), params={"label": "bug"}, headers=h).json()["total"] == 1
    assert client.get(tasks_url(pid), params={"status": ["todo", "in_progress"]}, headers=h).json()["total"] == 3
    page = client.get(tasks_url(pid), params={"limit": 2, "offset": 2}, headers=h).json()
    assert page["total"] == 3 and len(page["items"]) == 1


def test_search_treats_wildcards_literally(client, workspace):
    create(client, workspace, title="100% coverage")
    create(client, workspace, title="Other")
    r = client.get(tasks_url(workspace["project"]["id"]), params={"q": "%"}, headers=workspace["owner"]).json()
    assert [t["title"] for t in r["items"]] == ["100% coverage"]


def test_priority_and_due_date_sorting(client, workspace):
    today = date.today()
    create(client, workspace, title="low", priority="low", due_date=str(today + timedelta(days=3)))
    create(client, workspace, title="urgent", priority="urgent")
    create(client, workspace, title="high", priority="high", due_date=str(today + timedelta(days=1)))
    h, pid = workspace["owner"], workspace["project"]["id"]

    by_priority = client.get(tasks_url(pid), params={"sort": "priority", "order": "desc"}, headers=h).json()["items"]
    assert [t["title"] for t in by_priority] == ["urgent", "high", "low"]
    by_due = client.get(tasks_url(pid), params={"sort": "due_date", "order": "asc"}, headers=h).json()["items"]
    assert [t["title"] for t in by_due] == ["high", "low", "urgent"]  # undated last


def test_overdue_filter_and_stats(client, workspace):
    yesterday = str(date.today() - timedelta(days=1))
    create(client, workspace, title="late", due_date=yesterday)
    create(client, workspace, title="late but done", due_date=yesterday, status="done")
    create(client, workspace, title="fine")
    h, pid = workspace["owner"], workspace["project"]["id"]
    assert client.get(tasks_url(pid), params={"overdue": True}, headers=h).json()["total"] == 1
    stats = client.get(f"/api/v1/projects/{pid}/stats", headers=h).json()
    assert stats["total"] == 3 and stats["overdue"] == 1 and stats["by_status"]["done"] == 1
    assert stats["completion_rate"] == round(1 / 3, 3)


def test_members_delete_only_their_own_tasks(client, workspace, add_member):
    member = add_member("member")
    owners_task = create(client, workspace)
    own_task = create(client, workspace, headers=member)
    assert client.delete(f"/api/v1/tasks/{owners_task['id']}", headers=member).status_code == 403
    assert client.delete(f"/api/v1/tasks/{own_task['id']}", headers=member).status_code == 204
    assert client.delete(f"/api/v1/tasks/{owners_task['id']}", headers=workspace["owner"]).status_code == 204


def test_archived_project_rejects_new_tasks(client, workspace):
    pid = workspace["project"]["id"]
    client.patch(f"/api/v1/projects/{pid}", json={"archived": True}, headers=workspace["owner"])
    assert client.post(tasks_url(pid), json={"title": "x"}, headers=workspace["owner"]).status_code == 409


def test_comments_and_activity(client, workspace, add_member):
    member = add_member("member")
    task = create(client, workspace)
    r = client.post(f"/api/v1/tasks/{task['id']}/comments", json={"body": "On it"}, headers=member)
    assert r.status_code == 201
    comments = client.get(f"/api/v1/tasks/{task['id']}/comments", headers=workspace["owner"]).json()
    assert [c["body"] for c in comments] == ["On it"]
    client.patch(f"/api/v1/tasks/{task['id']}", json={"priority": "urgent"}, headers=member)
    log = client.get(f"/api/v1/workspaces/{workspace['ws']['id']}/activity", headers=member).json()["items"]
    assert log[0]["changes"] == {"priority": {"from": "medium", "to": "urgent"}}


def test_validation_errors(client, workspace):
    pid = workspace["project"]["id"]
    h = workspace["owner"]
    assert client.post(tasks_url(pid), json={"title": ""}, headers=h).status_code == 422
    assert client.post(tasks_url(pid), json={"title": "x", "priority": "critical"}, headers=h).status_code == 422
    assert client.get(tasks_url(pid), params={"limit": 500}, headers=h).status_code == 422
