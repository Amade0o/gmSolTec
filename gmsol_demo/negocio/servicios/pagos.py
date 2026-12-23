"""Servicios de dinero: pagos, venta rápida (venta directa) y devoluciones.

Borrar lo cargado por error sigue las reglas del admin: solo en órdenes abiertas, y nunca algo que
deje dinero sin registrar.
"""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from ..models import Devolucion, OrdenTrabajo, Pago, Venta
from ..formato import pesos
from .caja import anular_origen, _exigir_que_no_quede_negativa
from .cobros import reservas, volver_a_reservar
from .historial import anotar
from .stock import reintegrar_venta
from .comun import ReglaDeNegocioError, exigir_orden_abierta


@transaction.atomic
def vender_directo(lineas, pagos, cliente=None, *, fiado=False, envio=None):
    """Crea una venta directa (sin orden) con sus productos y sus pagos.

    lineas: lista de LineaProductoVenta sin guardar (producto y cantidad_adquirida;
            si no traen precio_vendido se usa el precio de venta del producto).
    pagos:  lista de Pago sin guardar (metodo_pago y monto).
    Si algo falla, no se guarda nada.
    """
    if not lineas:
        raise ReglaDeNegocioError("Una venta necesita al menos un producto.")

    productos = [linea.producto_id for linea in lineas]
    if len(productos) != len(set(productos)):
        raise ReglaDeNegocioError("No repitas el mismo producto: sumá la cantidad en una sola línea.")

    for linea in lineas:
        if linea.precio_vendido is None:
            linea.precio_vendido = linea.producto.precio_venta

    total = sum(linea.subtotal for linea in lineas)
    pagado = sum(pago.monto for pago in pagos)
    if pagado > total or (pagado < total and not fiado):
        raise ReglaDeNegocioError("Los pagos deben sumar exactamente el total de la venta.")
    if pagado < total and cliente is None:
        raise ReglaDeNegocioError("Elegí un cliente para registrar la venta fiada.")
    if envio and (Venta.todos.filter(envio=envio).exists() or Pago.todos.filter(envio=envio).exists()):
        raise ReglaDeNegocioError("Este cobro ya se registró. Revisá el Registro de ventas.")

    venta = Venta.objects.create(cliente=cliente, total=total, fiada=pagado < total, envio=envio)
    for linea in lineas:
        linea.venta = venta
        linea.full_clean()
        linea.save()
    for pago in pagos:
        pago.venta = venta
        pago.full_clean()
        pago.save()
    return venta

@transaction.atomic
def agregar_pago(orden, metodo, monto, recargo_porcentaje=None, *, al_entregar=False, envio=None):
    """Pago de una orden abierta. Si no se indica el recargo, se copia del método."""
    orden = OrdenTrabajo.objects.get(pk=orden.pk)
    exigir_orden_abierta(orden)
    pago = Pago(envio=envio, orden_trabajo=orden, metodo_pago=metodo, monto=monto, recargo_porcentaje=recargo_porcentaje)
    pago.full_clean()               # no puede superar lo que falta pagar
    pago.save(al_entregar=al_entregar)
    return pago

def registrar_devolucion(orden, monto=None, linea_reparacion=None, nota=""):
    """Paso 1: registrar que HAY que devolver. El dinero sigue reservado."""
    devolucion = Devolucion(orden_trabajo=orden, monto=monto, linea_reparacion=linea_reparacion, nota=nota)
    devolucion.full_clean()         # orden abierta, no más de lo pagado, reparación válida
    devolucion.save()
    return devolucion


def monto_para_devolver(linea):
    """Cuánto se le devuelve al cliente si se devuelve esta reparación: lo que pagó de más
    una vez que la reparación sale del total, y nunca más que su precio.
    Ej.: pagó $10.000 de una orden de $55.000; si se devuelve una reparación de $15.000
    todavía debe $30.000, así que no hay nada para devolver (es 0)."""
    orden = linea.equipo.orden_trabajo
    cuenta = linea.equipo.estado != "no_arreglable" and linea.id not in orden.lineas_devueltas
    total_sin_la_linea = orden.total - (linea.subtotal if cuenta else 0)
    a_favor = orden.monto_pagado - orden.monto_a_devolver - total_sin_la_linea
    return max(min(linea.precio_vendido, a_favor), Decimal("0.00"))


@transaction.atomic
def devolver_reparacion(linea, metodo=None, nota=""):
    """Devuelve una reparación de la orden: deja de cobrarse (sigue a la vista, marcada como
    devuelta) y se registra la devolución del dinero. Con 'metodo' queda hecha en el acto;
    sin método queda pendiente en Devoluciones."""
    orden = linea.equipo.orden_trabajo
    exigir_orden_abierta(orden)
    if linea.devoluciones.exists():
        raise ReglaDeNegocioError("Esa reparación ya fue devuelta.")
    monto = monto_para_devolver(linea)
    if monto <= 0:
        raise ReglaDeNegocioError(
            f"No hay dinero para devolver por «{linea.reparacion}»: lo que pagó el cliente sigue cubriendo el resto "
            "de la orden. Si esa reparación no se hace, quitala desde la orden.")
    devolucion = registrar_devolucion(orden, monto=monto, linea_reparacion=linea, nota=nota)
    if metodo is not None:
        marcar_devuelta(devolucion, metodo)
    return devolucion


@transaction.atomic
def marcar_devuelta(devolucion, metodo):
    """Paso 2: el dinero YA se devolvió, con este método."""
    if not metodo:
        raise ReglaDeNegocioError("Elegí con qué método devolviste el dinero.")
    devolucion.refresh_from_db()
    if devolucion.anulado:
        raise ReglaDeNegocioError("Esta devolución está anulada.")
    if devolucion.devuelta:
        raise ReglaDeNegocioError("Esa devolución ya está hecha.")
    devolucion.metodo_pago = metodo
    devolucion.fecha_devolucion = timezone.now()
    devolucion.full_clean()
    devolucion.save()
    return devolucion

def _pago_vigente(pago):
    try:
        return Pago.objects.get(pk=pago.pk)
    except Pago.DoesNotExist:
        raise ReglaDeNegocioError("El pago ya fue anulado.") from None


def _preparar_edicion(pago):
    orden = pago.orden_trabajo
    exigir_orden_abierta(orden)

    libre = orden.monto_pagado - orden.monto_retenido
    if libre:
        volver_a_reservar(orden, libre)
    cuenta = pago.movimiento.caja.removeprefix("senas_")
    if reservas(orden)[cuenta] < pago.monto:
        raise ReglaDeNegocioError("Parte del pago ya se devolvió. Revisá las devoluciones de esta orden.")


@transaction.atomic
def editar_pago(pago, metodo, monto, recargo_porcentaje=None):
    pago = _pago_vigente(pago)
    if not pago.orden_trabajo_id:
        raise ReglaDeNegocioError("El pago pertenece a una venta.")
    _preparar_edicion(pago)
    mov = pago.movimiento
    anterior = f"{pesos(pago.monto)} · {pago.metodo_pago.nombre} · {pago.recargo_porcentaje}%"
    if pago.orden_trabajo.monto_pagado - pago.monto + monto < pago.orden_trabajo.monto_a_devolver:
        raise ReglaDeNegocioError("Revisá la devolución pendiente antes de reducir el pago.")
    pago.monto = monto
    pago.metodo_pago = metodo
    pago.recargo_porcentaje = metodo.recargo_porcentaje if recargo_porcentaje is None else recargo_porcentaje
    pago.full_clean()
    nuevo = f"{pesos(monto)} · {metodo.nombre} · {pago.recargo_porcentaje}%"
    if anterior == nuevo and mov.caja == "senas_" + metodo.cuenta:
        raise ReglaDeNegocioError("El pago ya tiene esos datos.")
    Pago.objects.filter(pk=pago.pk).update(monto=monto, metodo_pago=metodo, recargo_porcentaje=pago.recargo_porcentaje)
    _exigir_que_no_quede_negativa(mov.caja, -mov.monto, "la caja")
    mov.caja = "senas_" + metodo.cuenta
    mov.monto = monto
    mov.descripcion = f"Orden #{pago.orden_trabajo_id} · Pago #{pago.pk} · {metodo.nombre}"
    mov.full_clean()
    mov.save()
    anotar("dinero", "correccion", f"Editaste el pago #{pago.pk} de la orden #{pago.orden_trabajo_id}.",
           antes=anterior, despues=nuevo, movimiento_caja=mov)
    return pago


@transaction.atomic
def quitar_pago(pago):
    """Un pago cargado por error (si el cliente se lleva la plata, eso es una devolución)."""
    pago = _pago_vigente(pago)
    orden = pago.orden_trabajo
    if orden is None:
        raise ReglaDeNegocioError("Ese pago es de una venta: para sacarlo, anulá la venta.")
    exigir_orden_abierta(orden)
    pagado_sin_este = sum(p.monto for p in orden.pagos.exclude(pk=pago.pk))
    if sum(d.monto for d in orden.devoluciones.all()) > pagado_sin_este:
        raise ReglaDeNegocioError("Hay devoluciones que salen de ese pago: anulá primero la devolución.")
    _preparar_edicion(pago)
    anular_origen(pago.movimiento, "Pago cargado por error")
    Pago.objects.filter(pk=pago.pk).update(anulado=True)

@transaction.atomic
def anular_devolucion(devolucion):
    """Una devolución registrada por error, que todavía no se hizo. Si era de una reparación,
    la reparación vuelve a cobrarse."""
    devolucion.refresh_from_db()
    exigir_orden_abierta(devolucion.orden_trabajo)
    if devolucion.devuelta:
        raise ReglaDeNegocioError("Esa devolución ya se hizo (el dinero ya salió): no se puede anular.")
    if not Devolucion.objects.filter(pk=devolucion.pk).update(anulado=True):
        raise ReglaDeNegocioError("La devolución ya fue anulada.")
    anotar("dinero", "anulacion", f"Anulaste la devolución pendiente #{devolucion.pk} de la orden #{devolucion.orden_trabajo_id}.")

@transaction.atomic
def anular_venta_directa(venta):
    """Una venta rápida cargada por error: se conserva para auditoría."""
    if venta.orden_trabajo_id:
        raise ReglaDeNegocioError("La venta de una orden no se anula: es el cierre de la orden.")
    if not Venta.objects.filter(pk=venta.pk).update(anulado=True):
        raise ReglaDeNegocioError("La venta ya fue anulada.")
    for mov in venta.movimientos.filter(anulado=False):
        anular_origen(mov, "Venta cargada por error")
    Pago.objects.filter(venta=venta).update(anulado=True)
    reintegrar_venta(venta)
    anotar("dinero", "anulacion", f"Anulaste la venta #{venta.pk} de {pesos(venta.total)}.")

@transaction.atomic
def devolver_saldo_a_favor(orden, metodo):
    """Le devuelve al cliente todo lo que tiene a favor, con 'metodo': marca hechas las devoluciones
    pendientes y, si pagó de más sin devolución registrada, la registra y la marca hecha.
    Devuelve cuánto se devolvió en total."""
    exigir_orden_abierta(orden)
    devuelto = Decimal("0.00")
    for devolucion in orden.devoluciones.filter(fecha_devolucion__isnull=True):
        marcar_devuelta(devolucion, metodo)
        devuelto += devolucion.monto
    orden = OrdenTrabajo.objects.get(pk=orden.pk)       # números al día
    a_favor = -orden.monto_adeudado
    if a_favor > 0:
        marcar_devuelta(registrar_devolucion(orden, monto=a_favor, nota="Saldo a favor del cliente"), metodo)
        devuelto += a_favor
    if devuelto == 0:
        raise ReglaDeNegocioError("No hay dinero para devolverle al cliente.")
    return devuelto
