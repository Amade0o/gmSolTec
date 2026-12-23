"""Vínculo entre Caja y los cobros. Cada pase tiene dos renglones en la misma transacción."""
from decimal import Decimal

from django.db import transaction

from ..formato import pesos
from ..models import CAJAS_PRINCIPALES, OrdenTrabajo
from .caja import NOMBRE_CAJA, registrar_movimiento
from .comun import exigir_orden_abierta, ReglaDeNegocioError
from .historial import anotar


def ingresar_pago(pago, al_entregar):
    # Dentro de Pago.save para cubrir también los formularios del admin.
    orden = pago.orden_trabajo
    cuenta = pago.metodo_pago.cuenta
    reserva = orden and not orden.cerrada and not al_entregar
    caja = "senas_" + cuenta if reserva else cuenta
    origen = f"Orden #{orden.pk}" if orden else f"Venta #{pago.venta_id}"
    texto = f"{origen} · Pago #{pago.pk} · {pago.metodo_pago.nombre}"
    mov = registrar_movimiento(caja, "sena" if reserva else "cobro", pago.monto, texto,
                               orden=orden, pago=pago, venta=pago.venta)
    anotar("dinero", "alta", f"{texto}. Entraron {pesos(pago.monto)} en {NOMBRE_CAJA[caja]}.",
           despues=pesos(pago.monto), movimiento_caja=mov)


def reservas(orden):
    """Saldo de esta orden por medio, incluso si cambió la configuración del método."""
    saldos = dict.fromkeys(CAJAS_PRINCIPALES, Decimal("0.00"))
    for caja, monto in orden.movimientos.filter(anulado=False, caja__startswith="senas_").values_list("caja", "monto"):
        saldos[caja.removeprefix("senas_")] += monto
    return saldos


def _pasar(orden, cuenta, monto, motivo, venta=None, *, por_devolucion=False):
    """Un importe negativo vuelve de la caja disponible a señas."""
    if not monto:
        return
    origen, destino = "senas_" + cuenta, cuenta
    if monto < 0:
        origen, destino = destino, origen
        monto = -monto
    texto = f"Orden #{orden.pk} · {motivo}"
    for caja, valor in ((origen, -monto), (destino, monto)):
        mov = registrar_movimiento(caja, "pase_sena", valor, texto, orden=orden, venta=venta,
                                    por_devolucion=por_devolucion)
        verbo = "Entraron" if valor > 0 else "Salieron"
        anotar("dinero", "alta", f"{texto}. {verbo} {pesos(monto)} · {NOMBRE_CAJA[caja]}.",
               movimiento_caja=mov)


def entregar_senas(orden, venta):
    for cuenta, monto in reservas(orden).items():
        _pasar(orden, cuenta, monto, "Entrega del equipo", venta)


@transaction.atomic
def reservar_reparacion(orden):
    orden = OrdenTrabajo.objects.get(pk=orden.pk)
    exigir_orden_abierta(orden)
    resto = orden.por_liberar
    if resto <= 0:
        raise ReglaDeNegocioError("Ya está reservado todo lo necesario. Revisá los pagos.")
    # Primero se usa el medio del pago más reciente, hasta cubrir los productos.
    cuentas = orden.movimientos.filter(tipo="sena", anulado=False).values_list("caja", flat=True)
    disponibles = reservas(orden)
    for caja in dict.fromkeys(cuentas):
        cuenta = caja.removeprefix("senas_")
        monto = min(resto, disponibles[cuenta])
        _pasar(orden, cuenta, monto, "Productos pagados")
        resto -= monto
    if resto:
        raise ReglaDeNegocioError("Revisá las señas de esta orden.")


def volver_a_reservar(orden, importe):
    """Reponer desde las mismas cuentas a las que se liberaron productos."""
    for cuenta in CAJAS_PRINCIPALES:
        pases = orden.movimientos.filter(caja=cuenta, tipo="pase_sena", anulado=False,
                                          por_devolucion=False)
        libre = sum(pases.values_list("monto", flat=True))
        monto = min(importe, max(0, libre))
        _pasar(orden, cuenta, -monto, "Volver a reservar")
        importe -= monto
    if importe:
        raise ReglaDeNegocioError("Revisá los importes reservados de esta orden.")


def egresar_devolucion(dev):
    """Solo al confirmar que salió dinero. Nunca usar señas de otra orden."""
    orden = dev.orden_trabajo
    cuenta = dev.metodo_pago.cuenta
    # La devolución ya está guardada. Calcular qué parte debe seguir reservada
    # al terminar y reponer primero cualquier faltante desde los productos.
    faltante = orden.reserva_necesaria + dev.monto - orden.monto_retenido
    if faltante > 0:
        volver_a_reservar(orden, faltante)
    fondos = reservas(orden)
    caja = "senas_" + cuenta
    if fondos[cuenta] < dev.monto:
        # Si se devuelve por otro medio, liberar el respaldo y pagar por el medio elegido.
        caja = cuenta
        restante = dev.monto
        for origen in sorted(fondos, key=lambda c: c != cuenta):
            monto = min(restante, fondos[origen])
            _pasar(orden, origen, monto, "Liberación para devolución", por_devolucion=True)
            restante -= monto
    texto = f"Orden #{orden.pk} · Devolución #{dev.pk} · {dev.metodo_pago.nombre}"
    mov = registrar_movimiento(caja, "devolucion", -dev.monto, texto, orden=orden, devolucion=dev)
    anotar("dinero", "alta", f"{texto}. Salieron {pesos(dev.monto)} de {NOMBRE_CAJA[caja]}.",
           movimiento_caja=mov)


@transaction.atomic
def reservar_todo(orden):
    orden = OrdenTrabajo.objects.get(pk=orden.pk)
    exigir_orden_abierta(orden)
    importe = orden.monto_pagado - orden.monto_retenido
    if importe <= 0:
        raise ReglaDeNegocioError("Todo lo pagado está en Señas.")
    volver_a_reservar(orden, importe)
