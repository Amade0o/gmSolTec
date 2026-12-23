"""Reglas de stock disponible. La cantidad sale de sumar movimientos."""
from django.db import transaction
from django.db.models import Sum

from ..models import MovimientoStock, Producto
from .comun import ReglaDeNegocioError
from .historial import anotar


class StockInsuficiente(ReglaDeNegocioError):
    def __init__(self, producto, disponible, pedido):
        self.producto = producto
        super().__init__(f"No alcanza el stock de {producto.nombre}. Hay {disponible} y pediste {pedido}. "
                         "Si el conteo real es distinto, corregí el stock primero.")


def disponible(producto):
    return producto.movimientos_stock.aggregate(total=Sum("cantidad", default=0))["total"]


def _mover(producto, tipo, cantidad, nota="", *, linea_orden=None, venta=None, envio=None):
    anterior = disponible(producto)
    nuevo = anterior + cantidad
    if nuevo < 0:
        raise StockInsuficiente(producto, anterior, -cantidad)
    movimiento = MovimientoStock.objects.create(
        producto=producto, tipo=tipo, cantidad=cantidad, nota=nota, linea_orden=linea_orden,
        orden_id=linea_orden.orden_trabajo_id if linea_orden else None, venta=venta, envio=envio,
    )
    unidades = abs(cantidad)
    if unidades == 1:
        detalle = "Entró 1 unidad" if cantidad > 0 else "Salió 1 unidad"
    else:
        detalle = f"Entraron {unidades} unidades" if cantidad > 0 else f"Salieron {unidades} unidades"
    anotar("stock", "correccion" if tipo == "conteo" else "alta",
           f"{movimiento.get_tipo_display()}. {detalle} de {producto.nombre}. Disponibles: {nuevo}.",
           antes=str(anterior), despues=str(nuevo))
    return movimiento


def descontar_venta(linea):
    producto = Producto.objects.get(pk=linea.producto_id)
    if producto.lleva_stock:
        _mover(producto, "venta", -linea.cantidad_adquirida, f"Venta #{linea.venta_id}", venta=linea.venta)


def reintegrar_venta(venta):
    for salida in venta.movimientos_stock.filter(tipo="venta"):
        _mover(salida.producto, "reintegro", -salida.cantidad, f"Anulación de venta #{venta.pk}", venta=venta)


def apartar_producto(linea):
    producto = Producto.objects.get(pk=linea.producto_id)
    if not producto.lleva_stock:
        return
    apartado = -linea.movimientos_stock.aggregate(total=Sum("cantidad", default=0))["total"]
    falta = linea.cantidad_adquirida - apartado
    if falta > 0:
        _mover(producto, "apartado", -falta, f"Orden #{linea.orden_trabajo_id}", linea_orden=linea)


def reintegrar_producto(linea):
    apartado = -linea.movimientos_stock.aggregate(total=Sum("cantidad", default=0))["total"]
    if apartado:
        _mover(linea.producto, "reintegro", apartado, f"Orden #{linea.orden_trabajo_id}", linea_orden=linea)


@transaction.atomic
def registrar_entrada_stock(producto, cantidad, nota="", *, envio=None):
    producto = Producto.objects.get(pk=producto.pk)
    if not producto.lleva_stock:
        raise ReglaDeNegocioError("Activá el control de stock antes de registrar una entrada.")
    if type(cantidad) is not int or cantidad <= 0:
        raise ReglaDeNegocioError("La entrada debe ser una cantidad entera mayor a cero.")
    if envio and MovimientoStock.objects.filter(envio=envio).exists():
        raise ReglaDeNegocioError("Esta entrada ya está registrada. Revisá los movimientos de stock.")
    return _mover(producto, "entrada", cantidad, nota, envio=envio)


@transaction.atomic
def guardar_conteo_stock(producto, cantidad, nota="", *, activar=False):
    producto = Producto.objects.get(pk=producto.pk)
    if type(cantidad) is not int or cantidad < 0:
        raise ReglaDeNegocioError("Escribí una cantidad entera igual o mayor a cero.")
    if activar:
        if producto.lleva_stock:
            raise ReglaDeNegocioError("El producto ya lleva stock. Usá Corregir stock.")
        producto.lleva_stock = True
        producto.save(update_fields=["lleva_stock"])
        anotar("stock", "alta", f"Activaste el control de stock de {producto.nombre}.")
    elif not producto.lleva_stock:
        raise ReglaDeNegocioError("El producto no lleva stock. Activá el control con un conteo inicial.")
    diferencia = cantidad - disponible(producto)
    if diferencia:
        tipo = "conteo" if producto.movimientos_stock.exists() else "inicial"
        _mover(producto, tipo, diferencia, nota)
    return cantidad


@transaction.atomic
def desactivar_control_stock(producto):
    producto = Producto.objects.get(pk=producto.pk)
    if producto.lleva_stock:
        producto.lleva_stock = False
        producto.save(update_fields=["lleva_stock"])
        anotar("stock", "correccion", f"Desactivaste el control de stock de {producto.nombre}.")
