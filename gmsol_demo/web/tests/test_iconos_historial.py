from decimal import Decimal as D

from django.urls import reverse

from negocio import servicios
from negocio.models import LineaProductoVenta, Pago
from .test_pantallas import Base


class IconosHistorialTests(Base):
    def test_cada_operacion_tiene_un_icono_y_una_etiqueta(self):
        servicios.cargar_saldo_inicial("efectivo", D("100"))
        gasto = servicios.registrar_movimiento_manual("gasto", "efectivo", D("30"))
        servicios.corregir_movimiento(gasto, D("35"))
        servicios.vender_directo(
            [LineaProductoVenta(producto=self.cable, cantidad_adquirida=1)],
            [Pago(metodo_pago=self.efectivo, monto=self.cable.precio_venta)],
        )
        pago = servicios.registrar_movimiento("senas_efectivo", "sena", D("10"), "Seña de prueba")
        servicios.anotar("dinero", "alta", "Seña de prueba", movimiento_caja=pago)
        respuesta = self.client.get(reverse("web:historial"))
        for icono, etiqueta in (("ventas", "Venta"), ("caja", "Pago de orden"), ("arca", "Gasto del negocio")):
            with self.subTest(etiqueta=etiqueta):
                self.assertContains(respuesta, f'#i-{icono}"')
                self.assertContains(respuesta, f"<strong>{etiqueta}</strong>")
        self.assertContains(respuesta, '<span class="cambio-estado">Corregido</span>')
        self.assertContains(respuesta, "<b>Antes</b> $ 30")
        self.assertContains(respuesta, "<b>Ahora</b> $ 35")
