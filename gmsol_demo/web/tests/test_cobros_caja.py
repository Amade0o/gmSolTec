from decimal import Decimal as D

from django.urls import reverse

from negocio import servicios
from negocio.models import LineaProductoOrden, MetodoPago, MovimientoCaja, Pago
from web.tests.test_pantallas import Base


class CobrosDesdeOrdenTests(Base):
    def setUp(self):
        super().setUp()
        self.orden_abierta = self.orden("1000")
        self.url = reverse("web:orden_detalle", args=[self.orden_abierta.pk])

    def test_doble_envio_del_mismo_pago(self):
        pagina = self.client.get(self.url)
        datos = {"accion": "pago", "pago-metodo_pago": self.efectivo.pk, "pago-monto": "100",
                 "envio": str(pagina.context["envio"])}
        self.assertContains(pagina, datos["envio"])
        self.client.post(self.url, datos)
        self.client.post(self.url, datos)
        self.assertEqual(Pago.objects.count(), 1)
        self.assertEqual(servicios.saldo_de("senas_efectivo"), D(100))

    def test_editar_desde_la_orden_y_volver_desde_caja(self):
        pago = servicios.agregar_pago(self.orden_abierta, self.efectivo, D(100))
        banco = MetodoPago.objects.create(nombre="Banco", cuenta="digital")
        prefijo = f"editar-{pago.pk}"
        self.assertContains(self.client.get(self.url), f'name="{prefijo}-monto"')
        respuesta = self.client.post(self.url, {"accion": "editar_pago", "pago": pago.pk,
                                               f"{prefijo}-metodo_pago": banco.pk, f"{prefijo}-monto": "125"})
        self.assertRedirects(respuesta, self.url)
        self.assertEqual(servicios.saldo_de("senas_efectivo"), 0)
        self.assertEqual(servicios.saldo_de("senas_digital"), 125)
        movimiento = MovimientoCaja.objects.get(pago=pago)
        self.assertContains(self.client.get(reverse("web:movimiento_caja", args=[movimiento.pk])), self.url)

    def test_liberar_y_volver_a_reservar(self):
        orden = self.orden_abierta
        servicios.agregar_producto(orden, LineaProductoOrden(producto=self.cable, cantidad_adquirida=1))
        servicios.agregar_pago(orden, self.efectivo, D(3500))
        self.assertContains(self.client.get(self.url), "Reservar solo la reparación")
        respuesta = self.client.post(self.url, {"accion": "reservar_reparacion"}, follow=True)
        self.assertContains(respuesta, "Volver a reservar todo")
        self.assertEqual(servicios.saldo_de("efectivo"), 2500)
        self.client.post(self.url, {"accion": "reservar_todo"})
        self.assertEqual(servicios.saldo_de("senas_efectivo"), 3500)
        self.assertEqual(servicios.saldo_de("efectivo"), 0)

    def test_reenvio_de_venta_rapida_no_duplica_el_cobro(self):
        from web.tests.test_pantallas import VentaRapidaTests
        url = reverse("web:venta_rapida")
        datos = VentaRapidaTests.datos(self, envio=str(self.client.get(url).context["envio"]))
        self.client.post(url, datos)
        self.client.post(url, datos)
        self.assertEqual(servicios.saldo_de("efectivo"), 5000)
        self.assertEqual(Pago.objects.count(), 1)
