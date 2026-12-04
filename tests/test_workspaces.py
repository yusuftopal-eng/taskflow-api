def url(ws_id: str, suffix: str = "") -> str:
    return f"/api/v1/workspaces/{ws_id}{suffix}"


def test_creator_becomes_owner(client, workspace):
    listed = client.get("/api/v1/workspaces", headers=workspace["owner"]).json()
    assert listed[0]["role"] == "owner"


def test_non_members_get_404(client, make_user, workspace):
    stranger = make_user()
    assert client.get(url(workspace["ws"]["id"], "/members"), headers=stranger).status_code == 404
    assert client.get(f"/api/v1/projects/{workspace['project']['id']}", headers=stranger).status_code == 404


def test_admin_cannot_grant_admin(client, workspace, add_member, make_user):
    admin = add_member("admin")
    other = make_user()
    r = client.post(
        url(workspace["ws"]["id"], "/members"), json={"email": other["X-Email"], "role": "admin"}, headers=admin
    )
    assert r.status_code == 403
    r = client.post(
        url(workspace["ws"]["id"], "/members"), json={"email": other["X-Email"], "role": "member"}, headers=admin
    )
    assert r.status_code == 201


def test_member_cannot_manage_members(client, workspace, add_member, make_user):
    member = add_member("member")
    other = make_user()
    r = client.post(url(workspace["ws"]["id"], "/members"), json={"email": other["X-Email"]}, headers=member)
    assert r.status_code == 403


def test_last_owner_cannot_be_demoted_or_leave(client, workspace):
    ws_id = workspace["ws"]["id"]
    owner_id = workspace["owner"]["X-User-Id"]
    r = client.patch(url(ws_id, f"/members/{owner_id}"), json={"role": "admin"}, headers=workspace["owner"])
    assert r.status_code == 409
    assert client.delete(url(ws_id, f"/members/{owner_id}"), headers=workspace["owner"]).status_code == 409


def test_member_can_leave(client, workspace, add_member):
    member = add_member("member")
    ws_id = workspace["ws"]["id"]
    assert client.delete(url(ws_id, f"/members/{member['X-User-Id']}"), headers=member).status_code == 204
    assert client.get(url(ws_id, "/members"), headers=member).status_code == 404


def test_only_owner_deletes_workspace(client, workspace, add_member):
    admin = add_member("admin")
    ws_id = workspace["ws"]["id"]
    assert client.delete(url(ws_id), headers=admin).status_code == 403
    assert client.delete(url(ws_id), headers=workspace["owner"]).status_code == 204


def test_activity_log_records_changes(client, workspace):
    ws_id = workspace["ws"]["id"]
    client.patch(url(ws_id), json={"name": "Acme Inc"}, headers=workspace["owner"])
    log = client.get(url(ws_id, "/activity"), headers=workspace["owner"]).json()
    actions = [a["action"] for a in log["items"]]
    assert actions[0] == "workspace.renamed"
    assert log["items"][0]["changes"] == {"name": {"from": "Acme", "to": "Acme Inc"}}
    assert "project.created" in actions
