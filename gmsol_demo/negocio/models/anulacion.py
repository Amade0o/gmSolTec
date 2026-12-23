"""Las operaciones anuladas siguen disponibles para auditoría con todos.all()."""
from django.db import models


class Vigentes(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(anulado=False)


class Anulable(models.Model):
    anulado = models.BooleanField(default=False, editable=False)
    objects = Vigentes()
    todos = models.Manager()

    class Meta:
        abstract = True
