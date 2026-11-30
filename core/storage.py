import mimetypes

from django.apps import apps
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class DatabaseStorage(Storage):
    """Store uploaded files in the configured SQL database via StoredDocument."""

    def _model(self):
        return apps.get_model("core", "StoredDocument")

    @staticmethod
    def _normalize(name):
        return name.replace("\\", "/")

    def _open(self, name, mode="rb"):
        normalized = self._normalize(name)
        doc = self._model().objects.filter(name=normalized).first()
        if doc is None:
            raise FileNotFoundError(f"Stored document not found: {normalized}")
        return ContentFile(bytes(doc.content), name=normalized)

    def _save(self, name, content):
        normalized = self._normalize(name)
        if hasattr(content, "seek"):
            content.seek(0)
        raw = content.read()
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        content_type = (
            getattr(content, "content_type", "")
            or mimetypes.guess_type(normalized)[0]
            or "application/octet-stream"
        )
        self._model().objects.update_or_create(
            name=normalized,
            defaults={
                "content": raw,
                "content_type": content_type[:120],
                "size": len(raw),
            },
        )
        return normalized

    def exists(self, name):
        return self._model().objects.filter(name=self._normalize(name)).exists()

    def delete(self, name):
        self._model().objects.filter(name=self._normalize(name)).delete()

    def size(self, name):
        size = (
            self._model()
            .objects.filter(name=self._normalize(name))
            .values_list("size", flat=True)
            .first()
        )
        if size is None:
            raise FileNotFoundError(f"Stored document not found: {name}")
        return size

    def url(self, name):
        return ""
