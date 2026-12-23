"""Pantallas de Productos."""
from decimal import Decimal

from django.urls import reverse
from django.db import connection
from django.test.utils import CaptureQueriesContext

from negocio import servicios
from negocio.models import CategoriaProducto, LineaProductoVenta, Pago, Producto
from negocio.servicios import vender_directo
from web.tests.test_pantallas import Base

D = Decimal


class ProductosTests(Base):
    def datos(self, **cambios):
        datos = {"nombre": "Cargador 20W", "categoria": self.cable.categoria_id, "marca": "",
                 "precio_compra": "4000", "precio_venta": "6000"}
        datos.update(cambios)
        return datos

    def test_piden_login(self):
        self.client.logout()
        for url in (reverse("web:productos"), reverse("web:producto_nuevo"),
                    reverse("web:producto_detalle", args=[self.cable.id])):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 302)

    def test_lista_filtros(self):
        viejo = Producto.objects.create(nombre="Cable micro USB", categoria=self.cable.categoria,
                                        precio_compra=D("500"), precio_venta=D("900"), activo=False)
        r = self.client.get(reverse("web:productos"))
        self.assertContains(r, "Cable USB-C")
        self.assertContains(r, "150 %")                 # (2500 - 1000) / 1000
        self.assertNotContains(r, viejo.nombre)
        r = self.client.get(reverse("web:productos") + "?estado=inactivos")
        self.assertContains(r, viejo.nombre)
        self.assertNotContains(r, "Cable USB-C<")
        otra = CategoriaProducto.objects.create(nombre="Fundas")
        r = self.client.get(reverse("web:productos") + f"?categoria={otra.id}")
        self.assertNotContains(r, "Cable USB-C<")
        r = self.client.get(reverse("web:productos") + "?q=usb-c")
        self.assertContains(r, "Cable USB-C")

    def test_busqueda_en_vivo_por_partes_categoria_y_sin_tilde(self):
        categoria = CategoriaProducto.objects.create(nombre="Protección")
        producto = Producto.objects.create(nombre="Vidrio Templádo A14", categoria=categoria,
                                          precio_compra=20, precio_venta=30)
        url = reverse("web:productos")
        respuesta = self.client.get(url, {"q": "A14 templa proteccion"}, HTTP_HX_REQUEST="true")
        self.assertTemplateUsed(respuesta, "web/productos/resultados.html")
        self.assertTemplateNotUsed(respuesta, "web/productos/lista.html")
        self.assertContains(respuesta, producto.nombre)
        self.assertNotContains(respuesta, self.cable.nombre)
        self.assertIn("HX-Request", respuesta.headers["Vary"])
        restaurada = self.client.get(url, {"q": "a14"}, HTTP_HX_REQUEST="true",
                                     HTTP_HX_HISTORY_RESTORE_REQUEST="true")
        self.assertTemplateUsed(restaurada, "web/productos/lista.html")

    def test_la_ficha_ofrece_agregar_stock_si_lo_controla(self):
        servicios.guardar_conteo_stock(self.cable, 0, activar=True)
        respuesta = self.client.get(reverse("web:producto_detalle", args=[self.cable.pk]))
        url = reverse("web:producto_stock", args=[self.cable.pk])
        self.assertContains(respuesta, f'href="{url}?accion=entrada">Agregar stock</a>')

    def test_la_busqueda_pagina_antes_de_sumar_stock(self):
        categoria = self.cable.categoria
        visibles = [
            Producto(nombre=f"Adaptador {n:02}", categoria=categoria, precio_compra=1, precio_venta=2)
            for n in range(51)
        ]
        Producto.objects.bulk_create(visibles)
        servicios.guardar_conteo_stock(visibles[0], 3)
        servicios.guardar_conteo_stock(visibles[-1], 7)
        url = reverse("web:productos")
        with CaptureQueriesContext(connection) as consultas:
            respuesta = self.client.get(url, {"q": "adapt"}, HTTP_HX_REQUEST="true")
        pagina = respuesta.context["pagina"]
        self.assertEqual(pagina.paginator.count, 51)
        self.assertEqual(len(pagina.object_list), 50)
        self.assertEqual(pagina.object_list[0].hay, 3)
        self.assertNotContains(respuesta, visibles[-1].nombre)
        consultas_stock = [query["sql"] for query in consultas if "negocio_movimientostock" in query["sql"]]
        self.assertEqual(len(consultas_stock), 1)
        self.assertIn(f"{visibles[-2].pk})", consultas_stock[0])
        self.assertNotIn(f", {visibles[-1].pk})", consultas_stock[0])

    def test_crear(self):
        r = self.client.post(reverse("web:producto_nuevo"), self.datos())
        nuevo = Producto.objects.get(nombre="Cargador 20W")
        self.assertRedirects(r, reverse("web:producto_detalle", args=[nuevo.id]))
        self.assertEqual(nuevo.precio_venta, D("6000"))

    def test_guardar_y_cargar_otro(self):
        r = self.client.post(reverse("web:producto_nuevo"), self.datos(despues="otro"))
        self.assertRedirects(r, reverse("web:producto_nuevo"))

    def test_nombre_repetido_no_guarda(self):
        r = self.client.post(reverse("web:producto_nuevo"), self.datos(nombre="Cable USB-C"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Producto.objects.filter(nombre="Cable USB-C").count(), 1)

    def test_editar_precio_con_categoria_desactivada(self):
        CategoriaProducto.objects.filter(pk=self.cable.categoria_id).update(activa=False)
        url = reverse("web:producto_detalle", args=[self.cable.id])
        r = self.client.post(url, self.datos(nombre="Cable USB-C", precio_venta="3000"))
        self.assertRedirects(r, url)
        self.cable.refresh_from_db()
        self.assertEqual(self.cable.precio_venta, D("3000"))

    def test_no_se_puede_elegir_una_categoria_desactivada(self):
        apagada = CategoriaProducto.objects.create(nombre="Viejas", activa=False)
        r = self.client.post(reverse("web:producto_nuevo"), self.datos(categoria=apagada.id))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Producto.objects.filter(nombre="Cargador 20W").exists())

    def test_desactivar_y_activar(self):
        url = reverse("web:producto_detalle", args=[self.cable.id])
        self.client.post(url, {"accion": "desactivar"})
        self.cable.refresh_from_db()
        self.assertFalse(self.cable.activo)
        self.client.post(url, {"accion": "activar"})
        self.cable.refresh_from_db()
        self.assertTrue(self.cable.activo)

    def test_ultimas_ventas(self):
        venta = vender_directo([LineaProductoVenta(producto=self.cable, cantidad_adquirida=1)],
                               [Pago(metodo_pago=self.efectivo, monto=D("2500"))])
        r = self.client.get(reverse("web:producto_detalle", args=[self.cable.id]))
        self.assertContains(r, f"Venta #{venta.id}")

    def test_margen_en_vivo(self):
        r = self.client.post(reverse("web:producto_margen"), {"precio_compra": "1000", "precio_venta": "800"})
        self.assertContains(r, "-20 %")
        self.assertContains(r, "Se vende por debajo del costo")
        r = self.client.post(reverse("web:producto_margen"), {"precio_compra": "", "precio_venta": "800"})
        self.assertContains(r, "Cargá los dos precios")
