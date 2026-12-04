"""Creates a demo workspace with users, a project and tasks. Idempotent."""

from datetime import date, timedelta

from sqlalchemy import select

from taskflow.db import SessionLocal
from taskflow.models import Membership, Priority, Project, Task, TaskStatus, User, Workspace
from taskflow.permissions import Role
from taskflow.security import hash_password


def main() -> None:
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == "ada@example.com")):
            print("Demo data already present.")
            return
        ada = User(email="ada@example.com", full_name="Ada Lovelace", password_hash=hash_password("demo1234"))
        alan = User(email="alan@example.com", full_name="Alan Turing", password_hash=hash_password("demo1234"))
        ws = Workspace(name="Demo Studio")
        db.add_all([ada, alan, ws])
        db.flush()
        db.add_all(
            [
                Membership(workspace_id=ws.id, user_id=ada.id, role=Role.OWNER),
                Membership(workspace_id=ws.id, user_id=alan.id, role=Role.MEMBER),
            ]
        )
        project = Project(workspace_id=ws.id, name="Website relaunch", description="Q1 marketing site")
        db.add(project)
        db.flush()
        today = date.today()
        db.add_all(
            [
                Task(project_id=project.id, title="Draft sitemap", status=TaskStatus.DONE, created_by_id=ada.id),
                Task(
                    project_id=project.id,
                    title="Design hero section",
                    priority=Priority.HIGH,
                    assignee_id=alan.id,
                    due_date=today + timedelta(days=3),
                    labels=["design"],
                    created_by_id=ada.id,
                ),
                Task(
                    project_id=project.id,
                    title="Fix contact form validation",
                    priority=Priority.URGENT,
                    status=TaskStatus.IN_PROGRESS,
                    due_date=today - timedelta(days=1),
                    labels=["bug"],
                    created_by_id=alan.id,
                ),
            ]
        )
        db.commit()
        print("Seeded demo data. Log in as ada@example.com / demo1234")


if __name__ == "__main__":
    main()
