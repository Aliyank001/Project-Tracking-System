import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from .analytics import model_data
from .models import Expenditure, ProgressReview, ProgressUpdate, Project, WorkItem


class AnalyticsRegressionTests(APITestCase):
    def setUp(self):
        self.manager = get_user_model().objects.create_superuser("analytics-admin")
        self.today = timezone.localdate()
        self.project = Project.objects.create(
            title="Task-based project", owner=self.manager, department="IT", status="active",
            planned_start=self.today - timedelta(days=20), planned_end=self.today + timedelta(days=10),
            approved_budget=1000, currency="USD",
        )
        self.item = WorkItem.objects.create(project=self.project, kind="task", title="Implementation",
            planned_start=self.project.planned_start, planned_end=self.project.planned_end, percent_complete=50)
        self.url = reverse("analytics", args=[self.project.pk])
        self.client.force_login(self.manager)

    def test_task_only_project_can_forecast_without_a_progress_report(self):
        data = self.client.get(self.url).data
        self.assertEqual(data["forecast"]["status"], "available")
        self.assertEqual(data["forecast"]["progress_source"], "equal_work_items")
        self.assertEqual(data["forecast"]["inputs"]["reported_completion"], .5)
        self.assertIn("work item", data["evm"]["method"])
        self.item.weight = 5
        self.item.save()
        self.assertEqual(self.client.get(self.url).data["forecast"]["progress_source"], "weighted_work_items")

    def test_each_scenario_input_changes_its_result_without_saving(self):
        Expenditure.objects.create(project=self.project, entered_by=self.manager, date=self.today,
            amount=200, category="Work", reference="AI-test")
        base = self.client.get(self.url).data["scenarios"][1]
        changed = self.client.get(self.url, {"budget_cut": 20, "price_increase": 15, "extra_days": 5, "resource_loss": 20}).data["scenarios"][1]
        self.assertEqual(Decimal(changed["budget"]), Decimal("800"))
        self.assertGreater(Decimal(changed["estimated_cost"]), Decimal(base["estimated_cost"]))
        self.assertGreater(changed["finish_date"], base["finish_date"])
        self.project.refresh_from_db()
        self.assertEqual(self.project.approved_budget, 1000)
        self.assertEqual(Expenditure.objects.count(), 1)
        self.assertEqual(self.client.get(self.url, {"resource_loss": 100}).status_code, 400)

    def test_overdue_project_never_predicts_a_past_finish_and_resource_loss_still_matters(self):
        self.project.planned_end = self.today - timedelta(days=40)
        self.project.planned_start = self.today - timedelta(days=80)
        self.project.save()
        baseline = self.client.get(self.url).data
        changed = self.client.get(self.url, {"resource_loss": 30}).data
        self.assertGreaterEqual(baseline["scenarios"][0]["finish_date"], self.today)
        self.assertGreaterEqual(baseline["forecast"]["days_late"], 40)
        self.assertGreater(changed["scenarios"][1]["finish_date"], baseline["scenarios"][1]["finish_date"])

    def test_closed_and_missing_input_reasons_are_explicit(self):
        self.project.approved_budget = 0
        self.project.planned_start = self.today + timedelta(days=1)
        self.project.save()
        reasons = self.client.get(self.url).data["forecast"]["reasons"]
        self.assertTrue(any("budget" in reason for reason in reasons))
        self.assertTrue(any("start date" in reason for reason in reasons))
        self.project.status = "completed"
        self.project.save()
        self.assertEqual(self.client.get(self.url).data["scenarios"], [])

    def test_model_failure_does_not_break_scenarios_or_reports(self):
        with patch("projects.analytics.model_data", side_effect=ValueError("corrupt model")), self.assertLogs("projects.analytics", level="WARNING"):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["forecast"]["status"], "insufficient_data")
        self.assertIn("model is unavailable", response.data["forecast"]["reasons"][0])
        self.assertEqual(len(response.data["scenarios"]), 3)
        self.assertEqual(self.client.get(reverse("report")).status_code, 200)

    def test_future_rejected_and_superseded_reports_are_excluded(self):
        original = ProgressUpdate.objects.create(project=self.project, author=self.manager,
            reporting_date=self.today - timedelta(days=1), percent_complete=95, summary="Old revision")
        ProgressUpdate.objects.create(project=self.project, author=self.manager, replaces=original,
            reporting_date=self.today - timedelta(days=2), percent_complete=20, summary="Current revision")
        ProgressUpdate.objects.create(project=self.project, author=self.manager,
            reporting_date=self.today + timedelta(days=1), percent_complete=100, summary="Future")
        rejected = ProgressUpdate.objects.create(project=self.project, author=self.manager,
            reporting_date=self.today, percent_complete=90, summary="Rejected")
        ProgressReview.objects.create(update=rejected, reviewer=self.manager, decision="correction_requested", comment="Incorrect")
        data = self.client.get(self.url).data
        self.assertEqual(data["forecast"]["inputs"]["reported_completion"], .2)
        report = self.client.get(reverse("report")).data["results"][0]
        self.assertEqual(report["progress"], 20)

    def test_corrupt_model_weights_are_rejected(self):
        model_data.cache_clear()
        broken = {"features": ["elapsed_fraction", "reported_completion", "spend_to_budget", "overdue_fraction"], "version": "bad", "metrics": {}, "delay": [1], "days": [1], "cost": [1]}
        try:
            with patch("pathlib.Path.read_text", return_value=json.dumps(broken)):
                with self.assertRaises(ValueError):
                    model_data()
        finally:
            model_data.cache_clear()

    def test_outsider_cannot_access_forecasts(self):
        outsider = get_user_model().objects.create_user("outsider")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.url).status_code, 404)
