"""Entradas y salidas de unidades disponibles."""
from django.db import models


class MovimientoStock(models.Model):
    TIPOS = [
        ("inicial", "Stock inicial"),
        ("entrada", "Entrada de mercadería"),
        ("venta", "Venta"),
        ("apartado", "Apartado para una orden"),
        ("reintegro", "Vuelta al stock"),
        ("conteo", "Corrección por conteo"),
    ]
    producto = models.ForeignKey("Producto", on_delete=models.PROTECT, related_name="movimientos_stock")
    orden = models.ForeignKey("OrdenTrabajo", null=True, blank=True, on_delete=models.PROTECT,
                              related_name="movimientos_stock")
    linea_orden = models.ForeignKey("LineaProductoOrden", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="movimientos_stock")
    venta = models.ForeignKey("Venta", null=True, blank=True, on_delete=models.PROTECT,
                              related_name="movimientos_stock")
    envio = models.UUIDField(null=True, blank=True, editable=False, unique=True)
    fecha = models.DateTimeField(auto_now_add=True)
    tipo = models.CharField(max_length=12, choices=TIPOS)
    cantidad = models.IntegerField()
    nota = models.CharField(max_length=200, blank=True)

    @property
    def cantidad_absoluta(self):
        return abs(self.cantidad)

    class Meta:
        ordering = ["-id"]
        verbose_name = "movimiento de stock"
        verbose_name_plural = "movimientos de stock"
        constraints = [
            models.CheckConstraint(condition=~models.Q(cantidad=0), name="movstock_cantidad_distinta_de_cero"),
        ]
