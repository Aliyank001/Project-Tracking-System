import json
import math
import logging
from datetime import timedelta
from decimal import Decimal
from functools import lru_cache

from django.db.models import Sum
from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Expenditure, WorkItem
from .progress import current_progress_updates
from .train_forecast import DATA_DIR, FEATURES, predict, sigmoid
from .access import portfolio_projects


class ScenarioInputs(serializers.Serializer):
    budget_cut = serializers.IntegerField(min_value=0, max_value=100, default=0)
    extra_days = serializers.IntegerField(min_value=0, max_value=365, default=0)
    price_increase = serializers.IntegerField(min_value=0, max_value=100, default=0)
    resource_loss = serializers.IntegerField(min_value=0, max_value=90, default=0)


def money(value):
    return str(value.quantize(Decimal("0.01")))


def scenarios(project, recorded, estimated_cost, late_days, inputs, today, completion=0):
    output = []
    for name, factor in (("best", Decimal("0.5")), ("base", Decimal(1)), ("worst", Decimal("1.5"))):
        budget_cut = min(Decimal(100), inputs["budget_cut"] * factor) / 100
        price = inputs["price_increase"] * factor / 100
        loss = min(Decimal(90), inputs["resource_loss"] * factor) / 100
        duration = max(1, (project.planned_end - project.planned_start).days)
        remaining_work = max(0, (project.planned_end - max(today, project.planned_start)).days)
        if project.planned_end <= today and completion < 100:
            remaining_work = max(1, round(duration * (1 - completion / 100)))
        resource_days = round(remaining_work * loss / (1 - loss))
        cost = recorded + max(Decimal(0), estimated_cost - recorded) * (1 + price)
        budget = project.approved_budget * (1 - budget_cut)
        base_finish = max(project.planned_end + timedelta(days=late_days), today)
        finish = base_finish + timedelta(days=round(inputs["extra_days"] * factor) + resource_days)
        delay = (finish - project.planned_end).days
        output.append({
            "case": name, "budget": money(budget), "estimated_cost": money(cost),
            "budget_gap": money(budget - cost), "extra_days": delay,
            "finish_date": finish,
        })
    return output


@lru_cache(maxsize=1)
def model_data():
    model = json.loads((DATA_DIR / "model.json").read_text(encoding="utf-8"))
    if not isinstance(model, dict) or model.get("features") != list(FEATURES):
        raise ValueError("Unexpected forecast features.")
    if not isinstance(model.get("version"), str) or not isinstance(model.get("metrics"), dict):
        raise ValueError("Missing forecast metadata.")
    for target in ("delay", "days", "cost"):
        weights = model.get(target)
        if not isinstance(weights, list) or len(weights) != len(FEATURES) + 1 or not all(
            isinstance(weight, (int, float)) and math.isfinite(weight) for weight in weights
        ):
            raise ValueError("Invalid forecast weights.")
    return model


@lru_cache(maxsize=1)
def forest_evaluation():
    path = DATA_DIR / "forest_evaluation.json"
    try:
        evaluation = json.loads(path.read_text(encoding="utf-8"))
        if not all(isinstance(evaluation.get(key), (int, float)) and math.isfinite(evaluation[key])
                   for key in ("held_out_projects", "delay_accuracy", "days_late_mae", "final_cost_ratio_mae")):
            return None
        return evaluation
    except (OSError, ValueError, TypeError, AttributeError):
        return None


@api_view(["GET"])
def analytics(request, project_id):
    project = get_object_or_404(portfolio_projects(request.user), pk=project_id)
    inputs = ScenarioInputs(data=request.query_params)
    inputs.is_valid(raise_exception=True)
    today = timezone.localdate()
    budget = project.approved_budget
    items = list(WorkItem.objects.filter(project=project, is_active=True))
    milestones = [item for item in items if item.kind == "milestone"]
    checkpoints = milestones or items
    latest = current_progress_updates().filter(project=project).first()
    if items and all(item.weight is not None for item in items):
        completion = sum(item.weight * item.percent_complete for item in items) / sum(item.weight for item in items)
        progress_source = "weighted_work_items"
    elif latest:
        completion, progress_source = latest.percent_complete, "progress_report"
    elif items:
        completion = sum(item.percent_complete for item in items) / len(items)
        progress_source = "equal_work_items"
    else:
        completion, progress_source = None, None
    recorded = Expenditure.objects.filter(project=project, date__lte=today).aggregate(
        total=Sum("amount")
    )["total"] or Decimal("0.00")
    basis = "milestone" if milestones else "work item"
    evm = {"method": f"Equal shares of approved budget per active {basis}; spending recorded through today."}
    estimate = max(budget, recorded)
    reasons = []
    if not checkpoints:
        reasons.append("Add at least one active task or milestone with completion recorded.")
    if budget <= 0:
        reasons.append("Set an approved budget greater than zero.")
    if project.planned_start > today:
        reasons.append("Forecasts become available when the planned project start date is reached.")
    if project.status in ("completed", "cancelled") or project.archived_at:
        reasons.append("This project is closed or archived; forecasts and what-if changes are disabled.")
    forecast = {"status": "insufficient_data", "reasons": reasons, "progress_source": progress_source}
    late_days = 0
    if checkpoints and budget > 0:
        pv = budget * sum(item.planned_end <= today for item in checkpoints) / len(checkpoints)
        ev = budget * sum(item.percent_complete for item in checkpoints) / (100 * len(checkpoints))
        cpi = ev / recorded if recorded else None
        spi = ev / pv if pv else None
        evm.update({
            "pv": money(pv), "ev": money(ev), "ac": money(recorded),
            "spi": round(spi, 3) if spi is not None else None, "cpi": round(cpi, 3) if cpi is not None else None,
            "schedule_status": ("behind plan" if spi < 1 else "on or ahead of plan") if spi is not None else None,
            "cost_status": ("over earned value" if cpi < 1 else "within earned value") if cpi is not None else None,
            "eac": money(budget / cpi) if cpi else None,
        })
        if cpi:
            estimate = max(recorded, budget / cpi)
        if not reasons:
            try:
                model = model_data()
            except (OSError, ValueError, KeyError, TypeError):
                logging.getLogger(__name__).warning("Forecast model could not be loaded.", exc_info=True)
                model = None
                forecast["reasons"] = ["The forecast model is unavailable. Reports and what-if calculations remain available."]
            if model:
                duration = max(1, (project.planned_end - project.planned_start).days)
                overdue = sum(item.planned_end < today and item.percent_complete < 100 for item in checkpoints)
                features = [
                    min(1, (today - project.planned_start).days / duration),
                    completion / 100,
                    min(1.5, float(recorded / budget)),
                    overdue / len(checkpoints),
                ]
                late_days = max(0, round(100 * predict(model["days"], features)))
                if completion < 100:
                    late_days = max(late_days, (today - project.planned_end).days)
                estimate = max(recorded, budget * Decimal(str(predict(model["cost"], features))))
                forecast = {
                    "status": "available", "method": model["version"],
                    "data_date": latest.reporting_date if progress_source == "progress_report" else today,
                    "progress_source": progress_source,
                    "delay_probability": round(sigmoid(predict(model["delay"], features)), 3),
                    "days_late": late_days, "final_cost": money(estimate), "evaluation": model["metrics"],
                    "limitation": "Trained and evaluated on synthetic records for coursework only.",
                    "inputs": dict(zip(model["features"], features)),
                    "warnings": (["The latest eligible progress report is stale; update it before relying on the forecast."]
                                 if progress_source == "progress_report" and latest.reporting_date < today - timedelta(days=settings.PROGRESS_STALE_DAYS) else []),
                }
    closed = project.status in ("completed", "cancelled") or project.archived_at is not None
    return Response({
        "as_of": timezone.now(), "currency": project.currency, "evm": evm, "forecast": forecast,
        "scenario_basis": "Best, base and worst apply 50%, 100% and 150% of the input shocks. Price affects only unspent work. Resource loss extends remaining duration.",
        "scenarios": [] if closed else scenarios(project, recorded, estimate, late_days, inputs.validated_data, today, completion or 0),
        "scenario_note": "Closed or archived projects cannot be simulated." if closed else "Simulations change no saved project data. When a forecast is unavailable, the baseline uses EVM where possible, otherwise the higher of approved budget and recorded spending.",
        "forest_evaluation": forest_evaluation(),
    })

