from pathlib import PurePath
from zipfile import is_zipfile

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from .models import ProjectMessage
from .tracking_views import ProjectTrackingMixin


class MessageSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()
    attachment = serializers.FileField(write_only=True, required=False, max_length=255)

    class Meta:
        model = ProjectMessage
        fields = ("id", "author", "author_name", "text", "created_at", "attachment", "attachment_name", "attachment_size")
        read_only_fields = ("id", "author", "created_at", "attachment_name", "attachment_size")

    def get_author_name(self, message):
        return message.author.get_full_name() or message.author.username

    def validate_attachment(self, file):
        if file.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Files must be 5 MB or smaller.")
        extension = PurePath(file.name).suffix.lower()
        signatures = {".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}
        text_extensions = {".txt", ".md", ".csv", ".json", ".py", ".js", ".jsx", ".ts", ".tsx", ".css", ".html"}
        if extension in signatures:
            valid = file.read(len(signatures[extension])) == signatures[extension]
        elif extension in {".zip", ".docx", ".xlsx", ".pptx"}:
            valid = is_zipfile(file)
        elif extension in text_extensions:
            try:
                content = file.read().decode("utf-8-sig")
                valid = "\x00" not in content
            except UnicodeDecodeError:
                valid = False
        else:
            raise serializers.ValidationError("Share PDF, PNG/JPEG, Office documents, ZIP, or UTF-8 text/code files.")
        file.seek(0)
        if not valid:
            raise serializers.ValidationError("The file contents do not match a supported format.")
        return file

    def validate(self, data):
        if not data.get("text", "").strip() and not data.get("attachment"):
            raise serializers.ValidationError("Write a message or attach a work file.")
        return data

    def create(self, validated_data):
        file = validated_data.pop("attachment", None)
        if file:
            validated_data.update(attachment_name=file.name, attachment_size=file.size, attachment_content=file.read())
        return super().create(validated_data)


class MessageCursor(serializers.Serializer):
    before = serializers.IntegerField(min_value=1, required=False)
    after = serializers.IntegerField(min_value=0, required=False)

    def validate(self, data):
        if "before" in data and "after" in data:
            raise serializers.ValidationError("Use either before or after.")
        return data


class ProjectChatView(ProjectTrackingMixin, GenericAPIView):
    serializer_class = MessageSerializer

    def get(self, request, *args, **kwargs):
        cursor = MessageCursor(data=request.query_params)
        cursor.is_valid(raise_exception=True)
        values = cursor.validated_data
        messages = ProjectMessage.objects.filter(project=self.project).select_related("author").defer("attachment_content")
        if "after" in values:
            rows = list(messages.filter(pk__gt=values["after"]).order_by("pk")[:50])
        else:
            older = messages.filter(pk__lt=values["before"]) if "before" in values else messages
            rows = list(reversed(list(older.order_by("-pk")[:50])))
        has_older = bool(rows) and messages.filter(pk__lt=rows[0].pk).exists()
        response = Response({"results": self.get_serializer(rows, many=True).data, "has_older": has_older})
        response["Cache-Control"] = "private, no-store"
        return response

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        project = self.project
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(project=project, author=request.user)
        return Response(serializer.data, status=201)


class ChatAttachmentView(ProjectTrackingMixin, GenericAPIView):
    def get(self, request, *args, **kwargs):
        message = get_object_or_404(ProjectMessage, project=self.project, pk=kwargs["pk"], attachment_size__gt=0)
        response = HttpResponse(bytes(message.attachment_content), content_type="application/octet-stream")
        response["Content-Disposition"] = content_disposition_header(True, message.attachment_name)
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response
