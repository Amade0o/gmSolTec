from decimal import Decimal as D
from uuid import uuid4

from django.urls import reverse

from negocio import servicios
from negocio.models import LineaProductoVenta, Venta
from . import test_pantallas


class PantallasFiadosTests(test_pantallas.Base):
    def venta_fiada(self):
        return servicios.vender_directo(
            [LineaProductoVenta(producto=self.cable, cantidad_adquirida=1)], [],
            cliente=self.juan, fiado=True,
        )

    def test_venta_rapida_totalmente_fiada_sin_filas_de_pago(self):
        url = reverse("web:venta_rapida")
        datos = test_pantallas.VentaRapidaTests.datos(self, **{"pago-0-metodo_pago": "", "fiado": "1",
                                                            "cliente": self.juan.pk, "envio": str(uuid4())})
        self.assertRedirects(self.client.post(url, datos), url)
        venta = Venta.objects.get()
        self.assertTrue(venta.fiada)
        self.assertEqual(venta.monto_adeudado, D("5000"))
        self.assertFalse(venta.pagos.exists())

    def test_las_dos_listas_separan_ventas_fiadas_y_ordenes_abiertas(self):
        venta = self.venta_fiada()
        orden = self.orden()
        url = reverse("web:me_deben")
        respuesta = self.client.get(url)
        self.assertContains(respuesta, "Ya entregado · Fiados")
        self.assertContains(respuesta, "Órdenes sin entregar")
        self.assertEqual([v.pk for v, _ in respuesta.context["fiados"]], [venta.pk])
        self.assertEqual([o.pk for o, _ in respuesta.context["pendientes"]], [orden.pk])

        self.assertRedirects(self.client.post(reverse("web:orden_pendiente_cobrar", args=[orden.pk]), {
            "metodo_pago": self.efectivo.pk, "monto": "100", "envio": uuid4(),
        }), url)
        self.assertEqual(servicios.saldo_de("senas_efectivo"), D("100"))
        self.assertEqual(servicios.saldo_de("efectivo"), D("0"))

        self.assertRedirects(self.client.post(reverse("web:fiado_cobrar", args=[venta.pk]), {
            "metodo_pago": self.efectivo.pk, "monto": "2500", "envio": uuid4(),
        }), url)
        self.assertEqual(servicios.saldo_de("efectivo"), D("2500"))
        self.assertEqual(self.client.get(url).context["fiados"], [])

    def test_entregar_debiendo_pasa_de_orden_sin_entregar_a_fiado(self):
        orden = self.orden(estado="arreglado")
        url = reverse("web:orden_entregar", args=[orden.pk])
        self.assertContains(self.client.get(url), "Entregar debiendo")
        self.assertRedirects(self.client.post(url, {"accion": "fiado", "saldo_confirmado": orden.monto_adeudado}),
                             reverse("web:orden_detalle", args=[orden.pk]))
        respuesta = self.client.get(reverse("web:me_deben"))
        self.assertEqual(respuesta.context["pendientes"], [])
        self.assertContains(respuesta, f"Orden #{orden.pk} entregada")
