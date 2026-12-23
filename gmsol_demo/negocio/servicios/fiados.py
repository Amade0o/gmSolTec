"""Cobrar saldos de una venta fiada o de una orden abierta."""
from django.db import transaction

from ..models import OrdenTrabajo, Pago, Venta
from .caja import anular_origen
from .comun import ReglaDeNegocioError, exigir_orden_abierta
from .pagos import agregar_pago


def _comprobar_cobro(pendiente, monto, envio):
    if envio and Pago.todos.filter(envio=envio).exists():
        raise ReglaDeNegocioError("Este cobro ya se registró. Revisá los pagos.")
    if pendiente <= 0:
        raise ReglaDeNegocioError("Ya no hay un saldo pendiente para cobrar.")
    if monto is None or monto <= 0:
        raise ReglaDeNegocioError("Ingresá un importe mayor a cero.")
    if monto > pendiente:
        raise ReglaDeNegocioError("El importe supera el saldo pendiente. Revisá cuánto falta cobrar.")


@transaction.atomic
def cobrar_fiado(venta, metodo, monto, recargo_porcentaje=None, *, envio=None):
    venta = Venta.todos.get(pk=venta.pk)
    if venta.anulado or not venta.fiada:
        raise ReglaDeNegocioError("Esta venta no admite cobros de fiado.")
    _comprobar_cobro(venta.monto_adeudado, monto, envio)
    pago = Pago(venta=venta, metodo_pago=metodo, monto=monto, recargo_porcentaje=recargo_porcentaje, envio=envio)
    pago.full_clean()
    pago.save()
    return pago


@transaction.atomic
def cobrar_pendiente_de_orden(orden, metodo, monto, recargo_porcentaje=None, *, envio=None):
    orden = OrdenTrabajo.todos.get(pk=orden.pk)
    exigir_orden_abierta(orden)
    if orden.monto_a_devolver > 0:
        raise ReglaDeNegocioError("Revisá primero la devolución pendiente de esta orden.")
    _comprobar_cobro(orden.monto_adeudado, monto, envio)
    return agregar_pago(orden, metodo, monto, recargo_porcentaje, envio=envio)


@transaction.atomic
def anular_cobro_de_fiado(pago, motivo=""):
    pago = Pago.todos.select_related("venta", "movimiento").get(pk=pago.pk)
    if pago.anulado or not pago.venta_id or pago.venta.anulado or not pago.venta.fiada:
        raise ReglaDeNegocioError("Este pago no se puede anular como cobro de fiado.")
    anular_origen(pago.movimiento, motivo or "Cobro de fiado cargado por error")
    Pago.objects.filter(pk=pago.pk).update(anulado=True)
