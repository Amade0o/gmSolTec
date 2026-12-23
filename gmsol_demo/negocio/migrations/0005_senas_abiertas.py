"""Al iniciar Caja, recuperar solo el dinero retenido. Las ventas históricas ya
están contempladas en los saldos de apertura. Nunca reproducir cobros cerrados.
"""
from decimal import Decimal

from django.db import migrations


def importar(apps, schema_editor):
    alias = schema_editor.connection.alias
    ordenes = apps.get_model("negocio", "OrdenTrabajo").objects.using(alias)
    movimientos = apps.get_model("negocio", "MovimientoCaja").objects.using(alias)
    cambios = apps.get_model("negocio", "Cambio").objects.using(alias)
    for orden in ordenes.filter(venta__isnull=True, anulado=False):
        saldos = {"efectivo": Decimal(0), "digital": Decimal(0)}
        for pago in orden.pagos.filter(anulado=False).select_related("metodo_pago"):
            cuenta = pago.metodo_pago.cuenta
            saldos[cuenta] += pago.monto
            mov = movimientos.create(orden=orden, pago=pago, caja="senas_" + cuenta, tipo="sena",
                                      monto=pago.monto, descripcion=f"Orden #{orden.pk} · Seña anterior #{pago.pk}")
            cambios.create(area="dinero", accion="alta", frase=mov.descripcion, movimiento_caja=mov)
        for dev in orden.devoluciones.filter(anulado=False, fecha_devolucion__isnull=False).select_related("metodo_pago"):
            preferida = dev.metodo_pago.cuenta if dev.metodo_pago else "efectivo"
            resto = dev.monto
            for cuenta in sorted(saldos, key=lambda c: c != preferida):
                monto = min(resto, saldos[cuenta])
                if monto:
                    mov = movimientos.create(orden=orden, caja="senas_" + cuenta, tipo="devolucion",
                                              monto=-monto, descripcion=f"Orden #{orden.pk} · Descuento por devolución previa #{dev.pk}")
                    cambios.create(area="dinero", accion="alta", frase=mov.descripcion, movimiento_caja=mov)
                    saldos[cuenta] -= monto
                    resto -= monto
            if resto:
                raise ValueError(f"Orden #{orden.pk} con devoluciones superiores a los pagos. Revisar antes de migrar.")


class Migration(migrations.Migration):
    dependencies = [("negocio", "0004_origen_movimientos")]
    operations = [migrations.RunPython(importar)]
