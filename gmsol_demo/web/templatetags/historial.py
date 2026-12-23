from django import template

register = template.Library()

TIPOS_CAJA = {
    "sena": ("i-caja", "Pago de orden"),
    "cobro": ("i-caja", "Pago"),
    "gasto": ("i-arca", "Gasto del negocio"),
    "compra_mercaderia": ("i-compras", "Pago de mercadería"),
    "devolucion": ("i-devol", "Devolución"),
    "retiro": ("i-salir", "Retiro personal"),
    "aporte": ("i-mas", "Aporte"),
    "saldo_inicial": ("i-caja", "Saldo inicial"),
    "pase": ("i-pase", "Pase entre cajas"),
    "pase_sena": ("i-pase", "Pase de señas"),
    "ajuste": ("i-conteo", "Ajuste de saldo"),
}


@register.filter
def tipo_de_cambio(cambio):
    if cambio.movimiento_caja_id:
        movimiento = cambio.movimiento_caja
        if movimiento.tipo == "cobro" and movimiento.venta_id:
            if movimiento.venta.fiada:
                return "i-caja", "Pago de fiado"
            return "i-ventas", "Venta"
        return TIPOS_CAJA.get(movimiento.tipo, ("i-caja", "Caja"))
    if cambio.area == "stock":
        return "i-productos", "Stock"
    if cambio.area == "ordenes":
        return "i-ordenes", "Orden"
    # Parte del historial anterior se guardó como frases sin movimiento asociado.
    if cambio.frase.startswith("Anulaste la venta #"):
        return "i-ventas", "Venta"
    if cambio.frase.startswith("Anulaste la devolución"):
        return "i-devol", "Devolución"
    return "i-caja", "Caja"
