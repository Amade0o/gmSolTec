from uuid import uuid4

from negocio import servicios as s
from negocio.models import LineaProductoVenta, MovimientoCaja, Pago, Venta
from .test_etapa3_correcciones import Base, D


class FiadosTests(Base):
    def venta(self, *, cliente=True, pagos=(), fiado=True, envio=None):
        return s.vender_directo(
            [LineaProductoVenta(producto=self.producto, cantidad_adquirida=1)],
            pagos, cliente=self.cliente if cliente else None, fiado=fiado, envio=envio,
        )

    def test_el_fiado_debe_ser_explicito_y_tener_cliente(self):
        for cliente, fiado in ((True, False), (False, True)):
            with self.subTest(cliente=cliente, fiado=fiado), self.assertRaises(s.ReglaDeNegocioError):
                self.venta(cliente=cliente, fiado=fiado)
        self.assertFalse(Venta.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())

    def test_venta_fiada_sin_cobro_aparta_stock_y_resiste_reenvio(self):
        s.guardar_conteo_stock(self.producto, 2, activar=True)
        envio = uuid4()
        venta = self.venta(envio=envio)
        self.assertEqual(venta.monto_adeudado, D("250"))
        with self.assertRaisesMessage(s.ReglaDeNegocioError, "Este cobro ya se registró"):
            self.venta(envio=envio)
        self.assertEqual(Venta.objects.count(), 1)
        self.assertEqual(s.disponible(self.producto), 1)
        self.assertFalse(Pago.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())

    def test_abono_fiado_descuenta_solo_base_y_evitar_excedente_o_duplicado(self):
        inicial = Pago(metodo_pago=self.efectivo, monto=D("100"))
        venta = self.venta(pagos=[inicial])
        with self.assertRaisesMessage(s.ReglaDeNegocioError, "supera el saldo"):
            s.cobrar_fiado(venta, self.tarjeta, D("150.01"))
        envio = uuid4()
        pago = s.cobrar_fiado(venta, self.tarjeta, D("50"), envio=envio)
        self.assertEqual(pago.recargo_monto, D("7.50"))
        self.assertEqual(s.saldo_de("digital"), D("50"))
        self.assertEqual(venta.monto_adeudado, D("100"))
        with self.assertRaisesMessage(s.ReglaDeNegocioError, "Este cobro ya se registró"):
            s.cobrar_fiado(venta, self.tarjeta, D("50"), envio=envio)
        s.cobrar_fiado(venta, self.efectivo, D("100"))
        self.assertEqual(venta.monto_adeudado, 0)
        self.assertEqual(s.saldo_de("efectivo"), D("200"))

    def test_anticipo_queda_en_senas_y_fiado_solo_se_cobra_luego_de_entregar(self):
        orden = self.crear_orden(cant_producto=1)
        s.cobrar_pendiente_de_orden(orden, self.efectivo, D("350"))
        self.assertEqual(s.saldo_de("senas_efectivo"), D("350"))
        self.assertEqual(s.saldo_de("efectivo"), 0)
        orden.equipos.update(estado="arreglado")
        venta = s.entregar_orden(orden, fiado=True, saldo_confirmado=D("900"))
        self.assertEqual(s.saldo_de("senas_efectivo"), 0)
        self.assertEqual(s.saldo_de("efectivo"), D("350"))
        self.assertEqual(venta.monto_adeudado, D("900"))
        s.cobrar_fiado(venta, self.tarjeta, D("400"))
        self.assertEqual(orden.monto_adeudado, D("500"))
        self.assertEqual(s.saldo_de("digital"), D("400"))
        self.assertEqual(s.saldo_de("senas_digital"), 0)
        self.assertEqual(len(venta.pagos_cliente), 2)

    def test_entrega_fiada_respeta_estado_saldo_y_devoluciones(self):
        orden = self.crear_orden()
        with self.assertRaisesMessage(s.ReglaDeNegocioError, "equipos pendientes"):
            s.entregar_orden(orden, fiado=True)
        orden.equipos.update(estado="arreglado")
        with self.assertRaisesMessage(s.ReglaDeNegocioError, "saldo cambió"):
            s.entregar_orden(orden, fiado=True, saldo_confirmado=D("200"))
        s.agregar_pago(orden, self.efectivo, D("200"))
        s.registrar_devolucion(orden, D("100"))
        with self.assertRaisesMessage(s.ReglaDeNegocioError, "Hay dinero para devolver"):
            s.entregar_orden(orden, fiado=True)
        with self.assertRaisesMessage(s.ReglaDeNegocioError, "devolución pendiente"):
            s.cobrar_pendiente_de_orden(orden, self.efectivo, D("100"))
        self.assertFalse(Venta.objects.exists())
        self.assertEqual(s.saldo_de("senas_efectivo"), D("200"))

    def test_anular_cobro_devuelve_la_deuda_solamente_si_hay_saldo_en_caja(self):
        venta = self.venta()
        pago = s.cobrar_fiado(venta, self.efectivo, D("150"))
        retiro = s.registrar_movimiento_manual("retiro", "efectivo", D("20"))
        with self.assertRaises(s.ReglaDeNegocioError):
            s.anular_cobro_de_fiado(pago)
        self.assertEqual(venta.monto_adeudado, D("100"))
        s.anular_movimiento(retiro)
        s.anular_cobro_de_fiado(pago)
        self.assertEqual(s.saldo_de("efectivo"), 0)
        self.assertEqual(venta.monto_adeudado, D("250"))
        pago.refresh_from_db()
        self.assertTrue(pago.anulado)
        self.assertTrue(pago.movimiento.anulado)
