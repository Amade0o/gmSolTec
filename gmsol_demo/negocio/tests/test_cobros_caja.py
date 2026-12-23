"""Integración de órdenes, ventas y devoluciones con el libro de caja."""
from decimal import Decimal as D
from unittest.mock import patch

from django.core.exceptions import ValidationError

from negocio import servicios as s
from negocio.models import Cambio, LineaProductoVenta, MovimientoCaja, Pago, Venta
from negocio.tests.test_etapa3_correcciones import Base


class CobrosCajaTests(Base):
    def saldos(self, efectivo=0, digital=0, sena=0, sena_digital=0):
        self.assertEqual(s.saldos(), {
            "efectivo": D(efectivo), "digital": D(digital),
            "senas_efectivo": D(sena), "senas_digital": D(sena_digital),
        })

    def venta(self):
        return s.vender_directo(
            [LineaProductoVenta(producto=self.producto, cantidad_adquirida=1)],
            [Pago(metodo_pago=self.efectivo, monto=D("150")), Pago(metodo_pago=self.tarjeta, monto=D("100"))])

    def test_entrega_cobra_saldo_y_pasa_una_sola_vez_la_sena(self):
        orden = self.crear_orden()
        s.agregar_pago(orden, self.tarjeta, D("199.99"))
        self.saldos(sena_digital="199.99")
        orden.equipos.update(estado="arreglado")
        s.entregar_orden(orden, self.efectivo)
        with self.assertRaises(s.ReglaDeNegocioError):
            s.entregar_orden(orden, self.efectivo)
        self.saldos(efectivo="800.01", digital="199.99")
        self.assertEqual(orden.movimientos.filter(tipo="cobro").count(), 1)

    def test_cambiar_configuracion_del_metodo_no_mueve_una_sena_vieja(self):
        orden = self.crear_orden()
        s.agregar_pago(orden, self.tarjeta, D("1000"))
        self.tarjeta.cuenta = "efectivo"
        self.tarjeta.save()
        orden.equipos.update(estado="arreglado")
        s.cerrar_orden(orden)
        self.saldos(digital=1000)

    def test_error_al_pasar_sena_revierte_venta_pago_e_historial(self):
        orden = self.crear_orden()
        orden.equipos.update(estado="arreglado")
        s.agregar_pago(orden, self.efectivo, D("50"))
        with patch("negocio.servicios.cobros._pasar", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                s.entregar_orden(orden, self.tarjeta)
        self.saldos(sena=50)
        self.assertFalse(Venta.objects.exists())
        self.assertEqual(Pago.objects.count(), 1)
        self.assertEqual(Cambio.objects.count(), 1)

    def test_venta_mixta_y_anulacion_preservan_historial(self):
        venta = self.venta()
        self.saldos(150, 100)
        s.anular_venta_directa(venta)
        self.saldos()
        self.assertEqual(venta.movimientos.filter(anulado=True).count(), 2)
        self.assertEqual(Pago.todos.filter(anulado=True).count(), 2)
        self.assertTrue(Venta.todos.get().anulado)
        with self.assertRaises(s.ReglaDeNegocioError):
            s.anular_venta_directa(venta)

    def test_sin_fondos_no_anula_una_parte_de_la_venta(self):
        venta = self.venta()
        s.registrar_movimiento("efectivo", "retiro", D("-1"), "Prueba")
        with self.assertRaises(s.ReglaDeNegocioError):
            s.anular_venta_directa(venta)
        self.saldos(149, 100)
        self.assertTrue(Venta.objects.exists())
        self.assertEqual(Pago.objects.count(), 2)

    def test_devolucion_pendiente_y_doble_confirmacion(self):
        orden = self.crear_orden()
        self.pagar(orden, "500")
        dev = s.registrar_devolucion(orden, D("200"))
        copia = orden.devoluciones.get()
        self.saldos(sena=500)
        s.marcar_devuelta(dev, self.efectivo)
        with self.assertRaises(s.ReglaDeNegocioError):
            s.marcar_devuelta(copia, self.efectivo)
        self.saldos(sena=300)

    def test_devolucion_cruzada_respeta_otra_orden_y_exige_disponible(self):
        self.pagar(self.crear_orden(), "500")
        orden = self.crear_orden()
        self.pagar(orden, "300", self.tarjeta)
        dev = s.registrar_devolucion(orden, D("200"))
        with self.assertRaises(s.ReglaDeNegocioError):
            s.marcar_devuelta(dev, self.efectivo)
        self.saldos(sena=500, sena_digital=300)
        self.assertFalse(orden.devoluciones.get().devuelta)
        s.cargar_saldo_inicial("efectivo", D("200"))
        s.marcar_devuelta(dev, self.efectivo)
        self.saldos(digital=200, sena=500, sena_digital=100)

    def test_liberar_productos_y_entregar_sin_duplicar(self):
        orden = self.crear_orden(cant_producto=1)
        self.pagar(orden, "950")
        self.pagar(orden, "300", self.tarjeta)
        s.reservar_reparacion(orden)
        self.saldos(digital=250, sena=950, sena_digital=50)
        with self.assertRaises(s.ReglaDeNegocioError):
            s.reservar_reparacion(orden)
        orden.equipos.update(estado="arreglado")
        s.cerrar_orden(orden)
        self.saldos(950, 300)

    def test_se_puede_reponer_una_reserva_parcial(self):
        orden = self.crear_orden(cant_producto=1)
        self.pagar(orden, "1100")
        s.reservar_reparacion(orden)
        self.saldos(100, sena=1000)
        s.reservar_todo(orden)
        self.saldos(sena=1100)

    def test_pago_en_exceso_no_se_libera_como_producto(self):
        orden = self.crear_orden(cant_producto=1)
        self.pagar(orden, "1250")
        orden.equipos.update(estado="no_arreglable")
        s.reservar_reparacion(orden)
        self.saldos(250, sena=1000)
        s.devolver_saldo_a_favor(orden, self.efectivo)
        self.saldos(250)

    def test_editar_y_quitar_reponen_productos_y_conservan_movimiento(self):
        orden = self.crear_orden(cant_producto=1)
        pago = self.pagar(orden, "1250")
        s.reservar_reparacion(orden)
        s.editar_pago(pago, self.tarjeta, D("500"))
        self.saldos(sena_digital=500)
        s.quitar_pago(pago)
        self.saldos()
        mov = MovimientoCaja.objects.get(pago=pago)
        self.assertTrue(mov.anulado)
        self.assertEqual(mov.cambios.count(), 3)

    def test_edicion_invalida_revierte_tambien_el_pase(self):
        orden = self.crear_orden(cant_producto=1)
        pago = self.pagar(orden, "1250")
        s.reservar_reparacion(orden)
        with self.assertRaises(ValidationError):
            s.editar_pago(pago, self.tarjeta, D("1300"))
        self.saldos(250, sena=1000)

    def test_devolucion_recompone_la_reserva_de_reparacion(self):
        orden = self.crear_orden(cant_producto=1)
        self.pagar(orden, "1250")
        s.reservar_reparacion(orden)
        dev = s.registrar_devolucion(orden, D("150"))
        s.marcar_devuelta(dev, self.efectivo)
        self.saldos(100, sena=1000)
        self.assertEqual(orden.por_liberar, 0)

    def test_no_se_puede_quitar_una_sena_parcialmente_devuelta(self):
        orden = self.crear_orden()
        pago = self.pagar(orden, "500")
        self.pagar(orden, "300", self.tarjeta)
        s.marcar_devuelta(s.registrar_devolucion(orden, D("100")), self.efectivo)
        with self.assertRaises(s.ReglaDeNegocioError):
            s.quitar_pago(pago)
        self.saldos(sena=400, sena_digital=300)

    def test_cambio_del_trabajo_avisa_que_falta_reservar(self):
        orden = self.crear_orden(cant_producto=1)
        self.pagar(orden, "1100")
        s.reservar_reparacion(orden)
        orden.equipos.get().lineas_reparacion.update(precio_vendido=D("1200"))
        self.assertEqual(orden.por_liberar, -100)
        s.reservar_todo(orden)
        self.saldos(sena=1100)

    def test_falla_del_historial_revierte_el_cobro(self):
        orden = self.crear_orden()
        with patch("negocio.servicios.cobros.anotar", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                s.agregar_pago(orden, self.tarjeta, D("0.01"))
        self.assertFalse(Pago.objects.exists())
        self.assertFalse(MovimientoCaja.objects.exists())

    def test_regresion_editar_recargo_conserva_importe_base_en_caja(self):
        orden = self.crear_orden()
        pago = s.agregar_pago(orden, self.tarjeta, D("199.99"), D("10"))

        s.editar_pago(pago, self.tarjeta, D("199.99"), D("20"))

        pago.refresh_from_db()
        self.assertEqual(pago.total_cobrado, D("239.99"))
        self.saldos(sena_digital="199.99")
        self.assertEqual(orden.movimientos.count(), 1)

    def test_falla_al_auditar_egreso_revierte_devolucion_cruzada_y_pases(self):
        orden = self.crear_orden()
        self.pagar(orden, "300", self.tarjeta)
        s.cargar_saldo_inicial("efectivo", D("200"))
        devolucion = s.registrar_devolucion(orden, D("200"))
        cambios_antes = Cambio.objects.count()
        anotar = s.anotar

        def fallar_en_egreso(*args, **kwargs):
            if kwargs["movimiento_caja"].tipo == "devolucion":
                raise RuntimeError("Falla al guardar el historial del egreso")
            return anotar(*args, **kwargs)

        with patch("negocio.servicios.cobros.anotar", side_effect=fallar_en_egreso):
            with self.assertRaisesRegex(RuntimeError, "historial del egreso"):
                s.marcar_devuelta(devolucion, self.efectivo)

        devolucion.refresh_from_db()
        self.assertFalse(devolucion.devuelta)
        self.assertIsNone(devolucion.metodo_pago_id)
        self.assertEqual(orden.movimientos.count(), 1)
        self.assertEqual(Cambio.objects.count(), cambios_antes)
        self.saldos(efectivo=200, sena_digital=300)
