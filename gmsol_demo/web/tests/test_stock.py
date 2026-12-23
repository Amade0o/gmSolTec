from uuid import uuid4

from django.urls import reverse

from negocio import servicios
from negocio.models import Venta
from . import test_pantallas


class PantallasStockTests(test_pantallas.Base):
    def setUp(self):
        super().setUp()
        servicios.guardar_conteo_stock(self.cable, 0, activar=True)
        self.stock = reverse("web:producto_stock", args=[self.cable.pk])

    def test_visible_en_productos_y_bloqueo_en_venta_rapida_hasta_cargar_stock(self):
        lista = self.client.get(reverse("web:productos"))
        self.assertContains(lista, f'href="{self.stock}"')
        self.assertContains(lista, "0 disponibles")
        url = reverse("web:venta_rapida")
        datos = test_pantallas.VentaRapidaTests.datos(self)
        agotado = self.client.post(url, datos)
        self.assertContains(agotado, "No alcanza el stock")
        self.assertContains(agotado, "Corregir stock de Cable USB-C")
        self.assertFalse(Venta.objects.exists())

        self.assertRedirects(self.client.post(self.stock, {"accion": "conteo", "cantidad": "2"}), self.stock)
        self.assertRedirects(self.client.post(url, datos), url)
        self.assertEqual(servicios.disponible(self.cable), 0)

    def test_entrada_reenviada_suma_una_sola_vez_y_no_mueve_caja(self):
        datos = {"accion": "entrada", "cantidad": "3", "envio": uuid4()}
        antes = servicios.saldos()
        self.assertRedirects(self.client.post(self.stock, datos), self.stock)
        self.assertContains(self.client.post(self.stock, datos), "Esta entrada ya está registrada")
        self.assertEqual(servicios.disponible(self.cable), 3)
        self.assertEqual(servicios.saldos(), antes)
        self.assertContains(self.client.get(self.stock), "3 unidades disponibles")

    def test_control_se_desactiva_y_se_reactiva_desde_la_ficha_de_stock(self):
        self.assertRedirects(self.client.post(self.stock, {"accion": "desactivar"}), self.stock)
        self.assertContains(self.client.get(self.stock), "No lleva stock")
        self.assertRedirects(self.client.post(self.stock, {"accion": "activar", "cantidad": "5"}), self.stock)
        self.assertContains(self.client.get(self.stock), "5 unidades disponibles")
