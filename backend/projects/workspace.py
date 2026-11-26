from django.db.models import Q
from rest_framework.decorators import api_view
from rest_framework import serializers
from rest_framework.response import Response

from .access import visible_projects, portfolio_projects, manages_project
from .models import WorkItem


def workspace_items(user):
    projects = visible_projects(user).filter(archived_at__isnull=True)
    items = WorkItem.objects.filter(project__in=projects)
    if not (user.is_superuser or user.has_perm("projects.view_projectauditevent")):
        items = items.filter(Q(project__owner=user) | Q(assignee=user))
    return items


@api_view(["GET"])
def workspace_work(request):
    from .views import ProjectPagination
    items = workspace_items(request.user).select_related("project", "assignee")
    class Filters(serializers.Serializer):
        project = serializers.UUIDField(required=False)
        status = serializers.ChoiceField(choices=["pending", "in_progress", "completed", "inactive", "overdue"], required=False)
        search = serializers.CharField(required=False, max_length=200)
    filters = Filters(data={key: value for key, value in request.query_params.items() if value})
    filters.is_valid(raise_exception=True)
    values = filters.validated_data
    if "project" in values:
        items = items.filter(project_id=values["project"])
    if "search" in values:
        items = items.filter(title__icontains=values["search"])
    status = values.get("status")
    if status == "inactive":
        items = items.filter(is_active=False)
    elif status:
        from django.utils import timezone
        items = items.filter(is_active=True)
        if status == "overdue":
            items = items.filter(percent_complete__lt=100, planned_end__lt=timezone.localdate())
        elif status == "completed":
            items = items.filter(percent_complete=100)
        elif status == "pending":
            items = items.filter(percent_complete=0)
        else:
            items = items.filter(percent_complete__gt=0, percent_complete__lt=100)
    pagination = ProjectPagination()
    page = pagination.paginate_queryset(items, request)
    return pagination.get_paginated_response([{
        "id": item.pk, "title": item.title, "kind": item.kind,
        "project_id": str(item.project_id), "project_title": item.project.title,
        "planned_start": item.planned_start, "planned_end": item.planned_end,
        "percent_complete": item.percent_complete, "is_active": item.is_active,
        "assignee": item.assignee.get_full_name() or item.assignee.username if item.assignee else "Unassigned",
    } for item in page])


@api_view(["GET"])
def workspace_team(request):
    projects = portfolio_projects(request.user).filter(archived_at__isnull=True).select_related("owner").prefetch_related("projectaccess_set__user")
    return Response([{
        "id": str(project.pk), "title": project.title,
        "manager": project.owner.get_full_name() or project.owner.username,
        "can_manage": manages_project(request.user, project),
        "members": [{"id": access.user_id, "name": access.user.get_full_name() or access.user.username}
                    for access in project.projectaccess_set.all()],
    } for project in projects])
