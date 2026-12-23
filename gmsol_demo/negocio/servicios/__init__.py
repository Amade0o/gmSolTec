"""Reglas del negocio, divididas por tema.

Las pantallas (app web) y el admin no tienen reglas: llaman a estas funciones. Los errores llegan
como ReglaDeNegocioError o como ValidationError (de full_clean).

    comun.py      ReglaDeNegocioError y el control de orden abierta
    ordenes.py    crear, editar, cambiar estados, cerrar y entregar órdenes
    pagos.py      pagos, venta rápida y devoluciones (y anular lo cargado por error)
    clientes.py   clientes y teléfonos
    caja.py       saldos de las cajas, saldo inicial, corregir y anular movimientos
    historial.py  anotar en el historial lo que se cargó, corrigió o anuló

Todo se importa acá, así el resto del código sigue usando `from negocio import servicios`
o `from negocio.servicios import cerrar_orden`.
"""
from .caja import (
    anular_movimiento, cargar_saldo_inicial, corregir_movimiento, registrar_movimiento,
    comparar_conteo, registrar_conteo, registrar_movimiento_manual, registrar_pase,
    saldo_de, saldos, tiene_saldo_inicial,
)
from .cobros import reservar_reparacion, reservar_todo
from .clientes import (
    agregar_telefono, crear_cliente, eliminar_cliente, marcar_telefono_principal, quitar_telefono,
)
from .comun import ReglaDeNegocioError, exigir_orden_abierta
from .historial import anotar
from .ordenes import (
    agregar_equipo, agregar_producto, agregar_reparacion, cambiar_estado_equipo, cerrar_orden,
    crear_orden, eliminar_orden, entregar_orden, quitar_equipo, quitar_producto, quitar_reparacion,
)
from .pagos import (
    agregar_pago, editar_pago, anular_devolucion, anular_venta_directa, devolver_reparacion,
    devolver_saldo_a_favor, marcar_devuelta, monto_para_devolver, quitar_pago, registrar_devolucion,
    vender_directo,
)
from .stock import StockInsuficiente, disponible, guardar_conteo_stock, registrar_entrada_stock, desactivar_control_stock
from .fiados import anular_cobro_de_fiado, cobrar_fiado, cobrar_pendiente_de_orden

__all__ = [
    "ReglaDeNegocioError", "exigir_orden_abierta",
    "agregar_equipo", "agregar_producto", "agregar_reparacion", "cambiar_estado_equipo",
    "cerrar_orden", "crear_orden", "eliminar_orden", "entregar_orden", "quitar_equipo",
    "quitar_producto", "quitar_reparacion",
    "agregar_pago", "anular_devolucion", "anular_venta_directa", "devolver_reparacion",
    "devolver_saldo_a_favor", "marcar_devuelta", "monto_para_devolver", "quitar_pago",
    "registrar_devolucion", "vender_directo",
    "agregar_telefono", "crear_cliente", "eliminar_cliente", "marcar_telefono_principal",
    "quitar_telefono",
    "anular_movimiento", "cargar_saldo_inicial", "corregir_movimiento", "registrar_movimiento",
    "registrar_movimiento_manual",
    "comparar_conteo", "registrar_conteo", "registrar_pase",
    "saldo_de", "saldos", "tiene_saldo_inicial",
    "anotar", "editar_pago", "reservar_reparacion", "reservar_todo",
    "StockInsuficiente", "disponible", "guardar_conteo_stock", "registrar_entrada_stock",
    "desactivar_control_stock",
    "anular_cobro_de_fiado", "cobrar_fiado", "cobrar_pendiente_de_orden",
]
