from datetime import timedelta
from io import BytesIO
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase, APIClient

from .models import Project, ProjectAccess, ProjectMessage, WorkItem


class ProjectChatTests(APITestCase):
    def setUp(self):
        call_command("setup_company_roles", verbosity=0)
        users = get_user_model().objects
        self.owner = users.create_user("manager")
        self.owner.groups.add(Group.objects.get(name="Project Managers"))
        self.officer = users.create_user("officer")
        self.officer.groups.add(Group.objects.get(name="Project Officers"))
        self.peer = users.create_user("peer")
        self.peer.groups.add(Group.objects.get(name="Project Officers"))
        self.outsider = users.create_user("outsider")
        today = timezone.localdate()
        self.project = Project.objects.create(title="Project chat", department="IT", owner=self.owner,
            planned_start=today, planned_end=today + timedelta(days=10), approved_budget=1000, currency="USD")
        self.other = Project.objects.create(title="Private project", department="IT", owner=self.outsider,
            planned_start=today, planned_end=today + timedelta(days=10), approved_budget=1000, currency="USD")
        for member in (self.officer, self.peer):
            ProjectAccess.objects.create(project=self.project, user=member)
        self.url = reverse("project-chat", args=[self.project.pk])
        self.client.force_login(self.officer)

    def test_members_share_messages_but_personal_work_remains_private(self):
        WorkItem.objects.create(project=self.project, assignee=self.peer, title="Private peer task", kind="task",
            planned_start=self.project.planned_start, planned_end=self.project.planned_end)
        response = self.client.post(self.url, {"text": "Frontend ready: https://example.com/work", "author": self.owner.pk}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["author"], self.officer.pk)
        self.client.force_login(self.peer)
        rows = self.client.get(self.url).data["results"]
        self.assertEqual(rows[0]["text"], "Frontend ready: https://example.com/work")
        self.assertEqual(rows[0]["author_name"], "officer")
        self.client.force_login(self.officer)
        self.assertEqual(self.client.get(reverse("work-item-list", args=[self.project.pk])).data["count"], 0)

    def test_outsiders_cross_project_and_removed_members_are_blocked(self):
        response = self.client.post(self.url, {"attachment": SimpleUploadedFile("work.txt", b"Shared work")}, format="multipart")
        message_id = response.data["id"]
        attachment = reverse("chat-attachment", args=[self.project.pk, message_id])
        cross_project = reverse("chat-attachment", args=[self.other.pk, message_id])
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url, {"text": "Not allowed"}).status_code, 404)
        self.assertEqual(self.client.get(attachment).status_code, 404)
        self.assertEqual(self.client.get(cross_project).status_code, 404)
        self.client.force_login(self.officer)
        ProjectAccess.objects.filter(project=self.project, user=self.officer).delete()
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(attachment).status_code, 404)
        self.assertEqual(self.client.post(self.url, {"text": "Still blocked"}).status_code, 404)

    def test_attachment_download_and_upload_validation(self):
        response = self.client.post(self.url, {"attachment": SimpleUploadedFile("work.txt", b"My shared work")}, format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("attachment_content", response.data)
        self.assertNotIn("attachment_content", self.client.get(self.url).data["results"][0])
        download = self.client.get(reverse("chat-attachment", args=[self.project.pk, response.data["id"]]))
        self.assertEqual(download.content, b"My shared work")
        self.assertIn("attachment;", download["Content-Disposition"])
        self.assertEqual(download["X-Content-Type-Options"], "nosniff")
        for name, content in [("bad.exe", b"MZ"), ("fake.pdf", b"<script>test</script>"), ("fake.zip", b"Not zip"), ("large.txt", b"x" * (5 * 1024 * 1024 + 1))]:
            result = self.client.post(self.url, {"attachment": SimpleUploadedFile(name, content)}, format="multipart")
            self.assertEqual(result.status_code, 400, name)
        zipped = BytesIO()
        with ZipFile(zipped, "w") as archive:
            archive.writestr("work.txt", "Source files")
        self.assertEqual(self.client.post(self.url, {"attachment": SimpleUploadedFile("source.zip", zipped.getvalue())}, format="multipart").status_code, 201)
        self.assertEqual(self.client.post(self.url, {"text": "  "}, format="json").status_code, 400)
        self.assertEqual(self.client.post(self.url, {"text": "x" * 4001}, format="json").status_code, 400)

    def test_cursor_history_and_incremental_delivery(self):
        ProjectMessage.objects.bulk_create([ProjectMessage(project=self.project, author=self.owner, text=str(index)) for index in range(55)])
        recent = self.client.get(self.url).data
        self.assertEqual([row["text"] for row in recent["results"]], [str(index) for index in range(5, 55)])
        self.assertTrue(recent["has_older"])
        old = self.client.get(self.url, {"before": recent["results"][0]["id"]}).data
        self.assertEqual([row["text"] for row in old["results"]], [str(index) for index in range(5)])
        self.assertFalse(old["has_older"])
        last_id = recent["results"][-1]["id"]
        self.assertEqual(self.client.get(self.url, {"after": last_id}).data["results"], [])
        self.client.post(self.url, {"text": "New message"})
        self.assertEqual(self.client.get(self.url, {"after": last_id}).data["results"][0]["text"], "New message")
        self.assertEqual(self.client.get(self.url, {"before": last_id, "after": 0}).status_code, 400)

    def test_archived_history_is_read_only_and_auth_csrf_required(self):
        self.client.post(self.url, {"text": "Preserved conversation"})
        self.project.archived_at = timezone.now()
        self.project.save()
        self.assertEqual(self.client.get(self.url).data["results"][0]["text"], "Preserved conversation")
        self.assertEqual(self.client.post(self.url, {"text": "Not allowed"}).status_code, 400)
        secured = APIClient(enforce_csrf_checks=True)
        self.assertEqual(secured.get(self.url).status_code, 403)
        secured.force_login(self.peer)
        self.assertEqual(secured.post(self.url, {"text": "No CSRF"}).status_code, 403)

    def test_reviewer_and_auditor_can_join_the_authorized_conversation(self):
        for name in ("Reviewers", "Auditors"):
            member = get_user_model().objects.create_user(name)
            member.groups.add(Group.objects.get(name=name))
            ProjectAccess.objects.create(project=self.project, user=member)
            self.client.force_login(member)
            self.assertEqual(self.client.post(self.url, {"text": "Team feedback"}).status_code, 201)
