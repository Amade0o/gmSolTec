from decimal import Decimal as D

from negocio import servicios
from negocio.models import LineaProductoOrden, LineaProductoVenta, MovimientoCaja, Pago, Producto, Venta
from negocio.tests.test_etapa3_correcciones import Base


class StockTests(Base):
    def setUp(self):
        super().setUp()
        servicios.guardar_conteo_stock(self.producto, 2, activar=True)

    def vender(self, *productos):
        lineas = [LineaProductoVenta(producto=p, cantidad_adquirida=n) for p, n in productos]
        total = sum(p.precio_venta * n for p, n in productos)
        return servicios.vender_directo(lineas, [Pago(metodo_pago=self.efectivo, monto=total)])

    def test_vender_la_ultima_unidad_y_anular_conserva_stock_y_costo_historico(self):
        venta = self.vender((self.producto, 2))
        self.assertEqual(servicios.disponible(self.producto), 0)
        with self.assertRaises(servicios.StockInsuficiente):
            self.vender((self.producto, 1))
        self.producto.precio_compra = D("175")
        self.producto.save(update_fields=["precio_compra"])
        self.assertEqual(venta.lineas_producto.get().precio_costo_unitario, D("100"))
        servicios.anular_venta_directa(venta)
        self.assertEqual(servicios.disponible(self.producto), 2)
        self.assertEqual(servicios.saldo_de("efectivo"), D("0"))

    def test_venta_mixta_sin_stock_revierte_la_primera_linea_y_la_caja(self):
        agotado = Producto.objects.create(nombre="Agotado", categoria=self.producto.categoria,
                                         precio_compra=15, precio_venta=30)
        with self.assertRaises(servicios.StockInsuficiente):
            self.vender((self.producto, 1), (agotado, 1))
        self.assertEqual(servicios.disponible(self.producto), 2)
        self.assertFalse(Venta.objects.exists())
        self.assertFalse(Pago.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())

    def test_apartar_bloquea_venta_y_quitar_o_anular_devuelve_unidades(self):
        orden = self.crear_orden(cant_producto=2)
        self.assertEqual(servicios.disponible(self.producto), 0)
        with self.assertRaises(servicios.StockInsuficiente):
            self.vender((self.producto, 1))
        servicios.quitar_producto(orden.lineas_producto.get())
        self.assertEqual(servicios.disponible(self.producto), 2)
        servicios.agregar_producto(orden, LineaProductoOrden(producto=self.producto, cantidad_adquirida=1,
                                                             precio_vendido=D("250")))
        servicios.eliminar_orden(orden)
        self.assertEqual(servicios.disponible(self.producto), 2)
        with self.assertRaises(servicios.ReglaDeNegocioError):
            servicios.eliminar_orden(orden)

    def test_entregar_orden_con_un_apartado_no_descuenta_de_nuevo(self):
        orden = self.crear_orden(cant_producto=2)
        orden.equipos.update(estado="arreglado")
        self.producto.precio_compra = D("175")
        self.producto.save(update_fields=["precio_compra"])
        servicios.entregar_orden(orden, self.efectivo)
        self.assertEqual(servicios.disponible(self.producto), 0)
        self.assertEqual(orden.movimientos_stock.count(), 1)
        self.assertEqual(orden.lineas_producto.get().precio_costo_unitario, D("175"))

    def test_orden_anterior_sin_apartado_revalida_stock_y_revierte_cobro(self):
        servicios.desactivar_control_stock(self.producto)
        orden = self.crear_orden(cant_producto=2)
        orden.equipos.update(estado="arreglado")
        servicios.guardar_conteo_stock(self.producto, 1, activar=True)
        with self.assertRaises(servicios.StockInsuficiente):
            servicios.entregar_orden(orden, self.efectivo)
        self.assertFalse(orden.pagos.exists())
        self.assertFalse(Venta.objects.exists())
        self.assertEqual(servicios.saldo_de("efectivo"), D("0"))

    def test_sin_control_no_descontar_y_reactivar_requiere_conteo(self):
        servicios.desactivar_control_stock(self.producto)
        self.vender((self.producto, 4))
        self.assertFalse(self.producto.movimientos_stock.filter(tipo="venta").exists())
        servicios.guardar_conteo_stock(self.producto, 1, activar=True)
        self.assertEqual(servicios.disponible(self.producto), 1)
        with self.assertRaises(servicios.StockInsuficiente):
            self.vender((self.producto, 2))
