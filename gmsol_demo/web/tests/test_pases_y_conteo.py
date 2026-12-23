from decimal import Decimal as D
from unittest.mock import patch
from uuid import uuid4

from django.urls import reverse

from negocio import servicios
from negocio.models import Cambio, MovimientoCaja
from web.tests.test_caja_pantallas import BaseCaja


class PasesCajaTests(BaseCaja):
    def setUp(self):
        super().setUp()
        servicios.cargar_saldo_inicial("efectivo", D("100"))
        servicios.cargar_saldo_inicial("digital", D("10"))
        servicios.registrar_movimiento("senas_efectivo", "sena", D("50"), "Seña")
        self.url = reverse("web:caja")

    def test_nuevo_pase_y_reenvio_actualizan_solo_las_cajas_disponibles(self):
        formulario = self.client.get(self.url, {"movimiento": "pase"}).context["form_movimiento"]
        datos = {"accion": "pase", "origen": "efectivo", "destino": "digital", "monto": "40.01",
                 "envio": formulario["envio"].value()}

        self.assertRedirects(self.client.post(self.url, datos), self.url)
        self.assertContains(self.client.post(self.url, datos), "Este movimiento ya se registró")

        caja = self.client.get(self.url).context
        self.assertEqual((caja["efectivo"], caja["digital"], caja["senas_total"]), (D("59.99"), D("50.01"), D("50")))
        salida = MovimientoCaja.objects.get(envio=datos["envio"])
        self.assertEqual(salida.pase_entrada.monto, D("40.01"))
        self.assertEqual(Cambio.objects.filter(movimiento_caja__tipo="pase").count(), 2)

    def test_pase_no_acepta_senas_cajas_iguales_ni_saldo_insuficiente(self):
        for origen, destino, monto in (("efectivo", "efectivo", "10"), ("senas_efectivo", "digital", "10"),
                                       ("efectivo", "digital", "100.01")):
            with self.subTest(origen=origen, destino=destino, monto=monto):
                with self.assertRaises(servicios.ReglaDeNegocioError):
                    servicios.registrar_pase(origen, destino, D(monto))
        self.assertFalse(MovimientoCaja.objects.filter(tipo="pase").exists())

    def test_editar_y_anular_desde_el_destino_aplica_a_ambos_lados(self):
        salida = servicios.registrar_pase("digital", "efectivo", D("8"))
        destino = salida.pase_entrada
        url = reverse("web:movimiento_caja", args=[destino.pk])

        self.assertRedirects(self.client.post(url, {"accion": "corregir", "monto": "9.25", "nota": "Retiro bancario"}), url)
        self.assertEqual(servicios.saldo_de("digital"), D("0.75"))
        self.assertEqual(servicios.saldo_de("efectivo"), D("109.25"))
        self.assertRedirects(self.client.post(url, {"accion": "anular"}), self.url)
        self.assertEqual(MovimientoCaja.objects.filter(tipo="pase", anulado=True).count(), 2)
        self.assertEqual(servicios.saldo_de("digital"), D("10"))
        self.assertEqual(servicios.saldo_de("efectivo"), D("100"))

    def test_anulacion_y_edicion_invalidas_revierten_el_primer_lado(self):
        salida = servicios.registrar_pase("efectivo", "digital", D("20"))
        entrada = salida.pase_entrada
        servicios.registrar_movimiento_manual("gasto", "digital", D("30"))

        with self.assertRaises(servicios.ReglaDeNegocioError):
            servicios.anular_movimiento(entrada)
        with self.assertRaises(servicios.ReglaDeNegocioError):
            servicios.corregir_movimiento(salida, D("19"))
        salida.refresh_from_db()
        entrada.refresh_from_db()
        self.assertFalse(salida.anulado or entrada.anulado)
        self.assertEqual((salida.monto, entrada.monto), (D("-20"), D("20")))
        self.assertEqual(Cambio.objects.filter(movimiento_caja__tipo="pase").count(), 2)

    def test_error_de_historial_revierte_los_dos_movimientos_del_pase(self):
        with patch("negocio.servicios.caja.anotar", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            servicios.registrar_pase("efectivo", "digital", D("10"))
        self.assertFalse(MovimientoCaja.objects.filter(tipo="pase").exists())
        self.assertEqual(servicios.saldo_de("efectivo"), D("100"))


class ConteoCajaTests(BaseCaja):
    def setUp(self):
        super().setUp()
        servicios.cargar_saldo_inicial("efectivo", D("100"))
        servicios.cargar_saldo_inicial("digital", D("100"))
        servicios.registrar_movimiento("senas_efectivo", "sena", D("50"), "Seña")
        servicios.registrar_movimiento("senas_digital", "sena", D("25"), "Seña")
        self.url = reverse("web:caja")

    def comparar(self, caja, contado):
        datos = {"accion": "conteo", "caja": caja, "contado": contado, "envio": str(uuid4()), "nota": "Conteo"}
        respuesta = self.client.post(self.url, datos)
        return respuesta, datos

    def confirmar(self, respuesta, datos):
        revision = respuesta.context["revision_conteo"]
        return self.client.post(self.url, {**datos, "paso": "guardar", "esperado": revision["esperado"],
                                           "reserva": revision["reserva"]})

    def test_digital_compara_total_y_solo_ajusta_el_disponible(self):
        respuesta, datos = self.comparar("digital", "120.01")
        self.assertContains(respuesta, "Faltan $ 4,99")
        self.assertFalse(MovimientoCaja.objects.filter(tipo="ajuste").exists())

        self.assertRedirects(self.confirmar(respuesta, datos), self.url)
        ajuste = MovimientoCaja.objects.get(tipo="ajuste")
        self.assertEqual(ajuste.monto, D("-4.99"))
        self.assertEqual(servicios.saldo_de("digital"), D("95.01"))
        self.assertEqual(servicios.saldo_de("senas_digital"), D("25"))
        self.assertContains(self.confirmar(respuesta, datos), "Este movimiento ya se registró")
        self.assertRedirects(self.client.post(reverse("web:movimiento_caja", args=[ajuste.pk]),
                                              {"accion": "anular"}), self.url)
        self.assertEqual(servicios.saldo_de("digital"), D("100"))

    def test_efectivo_puede_contar_cero_o_mas_sin_tocar_senas(self):
        respuesta, datos = self.comparar("efectivo", "0")
        self.assertRedirects(self.confirmar(respuesta, datos), self.url)
        self.assertEqual(servicios.saldo_de("efectivo"), D("0"))
        respuesta, datos = self.comparar("efectivo", "1.01")
        self.assertContains(respuesta, "Sobran $ 1,01")
        self.assertRedirects(self.confirmar(respuesta, datos), self.url)
        self.assertEqual(servicios.saldo_de("efectivo"), D("1.01"))
        self.assertEqual(servicios.saldo_de("senas_efectivo"), D("50"))

    def test_conteo_igual_o_digital_menor_que_senas_no_crea_ajuste(self):
        respuesta, _ = self.comparar("digital", "125")
        self.assertContains(respuesta, "El saldo coincide.")
        respuesta, _ = self.comparar("digital", "24.99")
        self.assertContains(respuesta, "menor que las señas digitales")
        self.assertFalse(MovimientoCaja.objects.filter(tipo="ajuste").exists())

    def test_conteo_obliga_a_volver_a_comparar_si_cambia_la_caja(self):
        respuesta, datos = self.comparar("efectivo", "80")
        servicios.registrar_movimiento_manual("gasto", "efectivo", D("10"))

        self.assertContains(self.confirmar(respuesta, datos), "Volvé a comparar")
        self.assertEqual(servicios.saldo_de("efectivo"), D("90"))
        self.assertFalse(MovimientoCaja.objects.filter(tipo="ajuste").exists())
