from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import Project, ProjectAccess, WorkItem


class WorkspaceTests(APITestCase):
    def setUp(self):
        call_command("setup_company_roles", verbosity=0)
        users = get_user_model().objects
        self.manager = users.create_user("manager")
        self.employee = users.create_user("employee")
        self.peer = users.create_user("peer")
        self.manager.groups.add(Group.objects.get(name="Project Managers"))
        self.employee.groups.add(Group.objects.get(name="Project Officers"))
        self.peer.groups.add(Group.objects.get(name="Project Officers"))
        today = timezone.localdate()
        self.project = Project.objects.create(title="Workspace project", owner=self.manager, department="IT",
            planned_start=today - timedelta(days=30), planned_end=today + timedelta(days=30), approved_budget=1000, currency="USD")
        for user in (self.employee, self.peer):
            ProjectAccess.objects.create(project=self.project, user=user)
        fields = dict(project=self.project, kind="task", planned_start=today - timedelta(days=2), planned_end=today + timedelta(days=2))
        self.own = WorkItem.objects.create(title="My assignment", assignee=self.employee, **fields)
        self.other = WorkItem.objects.create(title="Private peer assignment", assignee=self.peer, **fields)

    def test_work_and_team_scope_and_removed_access(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse("workspace-work")).data["count"], 2)
        teams = self.client.get(reverse("workspace-team")).data
        self.assertEqual(len(teams[0]["members"]), 2)
        self.assertTrue(teams[0]["can_manage"])
        self.client.force_login(self.employee)
        rows = self.client.get(reverse("workspace-work")).data["results"]
        self.assertEqual([row["id"] for row in rows], [self.own.pk])
        self.assertEqual(self.client.get(reverse("workspace-team")).data, [])
        self.assertEqual(self.client.get(reverse("workspace-work"), {"search": "Private"}).data["count"], 0)
        self.assertEqual(self.client.get(reverse("workspace-work"), {"status": "", "search": ""}).data["count"], 1)
        self.assertEqual(self.client.get(reverse("workspace-work"), {"status": "completed"}).data["count"], 0)
        ProjectAccess.objects.filter(project=self.project, user=self.employee).delete()
        self.assertEqual(self.client.get(reverse("workspace-work")).data["count"], 0)

    def test_completion_snapshot_and_reporting(self):
        self.client.force_login(self.employee)
        url = reverse("work-item-detail", args=[self.project.pk, self.own.pk])
        self.assertEqual(self.client.patch(url, {"percent_complete": 100}, format="json").status_code, 200)
        self.own.refresh_from_db()
        self.assertIsNotNone(self.own.completed_at)
        saved_date = self.own.completed_at
        due_date = self.own.completed_due_date
        self.client.force_login(self.manager)
        self.client.patch(url, {"planned_end": (due_date + timedelta(days=10)).isoformat()}, format="json")
        self.own.refresh_from_db()
        self.assertEqual(self.own.completed_at, saved_date)
        self.assertEqual(self.own.completed_due_date, due_date)
        data = self.client.get(reverse("report")).data["delivery"]
        self.assertEqual(data["weekly_throughput"], 1)
        self.assertEqual(data["on_time_percent"], 100)
        self.assertEqual(data["total"], 2)
        self.client.patch(url, {"percent_complete": 50}, format="json")
        self.own.refresh_from_db()
        self.assertIsNone(self.own.completed_at)
        self.assertIsNone(self.own.completed_due_date)
        self.assertEqual(self.client.get(reverse("report")).data["delivery"]["weekly_throughput"], 0)

    def test_legacy_and_archived_items_are_not_fabricated(self):
        self.client.force_login(self.manager)
        WorkItem.objects.filter(pk=self.own.pk).update(percent_complete=100)
        data = self.client.get(reverse("report")).data["delivery"]
        self.assertEqual(data["undated_completions"], 1)
        self.assertEqual(data["weekly_throughput"], 0)
        self.assertIsNone(data["on_time_percent"])
        self.project.archived_at = timezone.now()
        self.project.save()
        self.assertEqual(self.client.get(reverse("workspace-work")).data["count"], 0)
        self.assertEqual(self.client.get(reverse("workspace-team")).data, [])
        self.assertEqual(self.client.get(reverse("report")).data["delivery"]["total"], 0)
