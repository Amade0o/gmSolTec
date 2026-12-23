"""Pantallas de la caja (etapa 4) y del historial de cambios.

Como el resto de las vistas, no tienen reglas: leen el formulario, llaman a negocio/servicios/
y redirigen (así F5 no guarda dos veces). Versión mínima para probar; se pule en el paso 4.7.
"""
from datetime import timedelta
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from negocio import servicios
from negocio.models import AREA_CHOICES, CAJA_CHOICES, CAJAS_PRINCIPALES, Cambio, MovimientoCaja
from negocio.servicios import ReglaDeNegocioError
from negocio.servicios.caja import TIPOS_MANUALES

from .forms_caja import (
    AnularMovimientoForm, ConteoForm, CorregirMovimientoForm, MovimientoManualForm,
    PaseForm, SaldoInicialForm, SalidaForm,
)
from .templatetags.formato import pesos

NOMBRE_CAJA = dict(CAJA_CHOICES)
CANTIDAD_MOVIMIENTOS = 100
ACCIONES_CAJA = {
    "aporte": {
        "titulo": "Ingresar dinero",
        "ayuda": "Registrá plata que agregaste al negocio de tu bolsillo.",
        "boton": "Registrar ingreso",
        "confirmacion": "¿Registrar un ingreso de {monto} en {caja}?",
    },
    "salida": {
        "titulo": "Registrar salida",
        "ayuda": "Elegí Retiro personal si sacaste plata para vos o Gasto del negocio si pagaste algo del local.",
        "boton": "Guardar salida",
        "confirmacion": "¿Registrar {monto} de {caja} como {motivo}?",
    },
    "compra_mercaderia": {
        "titulo": "Registrar pago de mercadería",
        "ayuda": "Anotá a quién le pagaste y de qué caja salió la plata. Este registro solo mueve Caja.",
        "boton": "Guardar pago de mercadería",
        "confirmacion": "¿Registrar un pago de {monto} a {nota} desde {caja}?",
    },
    "pase": {
        "titulo": "Pasar entre cajas",
        "ayuda": "Registrá un depósito o un retiro que ya hiciste entre Efectivo y Digital.",
        "boton": "Guardar pase",
        "confirmacion": "¿Registrar un pase de {monto} de {origen} a {destino}?",
    },
    "conteo": {
        "titulo": "Revisar saldo",
        "ayuda": "Para Efectivo, contá los billetes disponibles con las señas apartadas. "
                 "Para Digital, anotá el total de las cuentas del negocio, incluidas las señas.",
    },
}


def _avisar_error(request, error):
    for texto in (error.messages if isinstance(error, ValidationError) else [str(error)]):
        messages.error(request, texto)


def _formulario_movimiento_manual(request):
    es_envio = request.method == "POST"
    tipo = request.POST.get("accion") if es_envio else request.GET.get("movimiento")
    if tipo not in ACCIONES_CAJA or tipo == "conteo":
        return tipo, None, None
    datos_post = request.POST if es_envio else None
    inicial = {"envio": uuid4()}
    if tipo == "salida":
        form = SalidaForm(datos_post, initial=inicial)
    elif tipo == "pase":
        form = PaseForm(datos_post, initial=inicial)
    else:
        form = MovimientoManualForm(datos_post, tipo=tipo, initial=inicial)
    if es_envio and form.is_valid():
        datos = form.cleaned_data.copy()
        try:
            if tipo == "pase":
                movimiento = servicios.registrar_pase(**datos)
            else:
                movimiento = servicios.registrar_movimiento_manual(datos.pop("motivo", tipo), **datos)
        except (ValidationError, ReglaDeNegocioError) as error:
            _avisar_error(request, error)
        else:
            messages.success(request, f"{movimiento.descripcion} de {pesos(movimiento.monto_absoluto)} registrado.")
            return tipo, form, redirect("web:caja")
    return tipo, form, None


def _revisar_conteo(request):
    if request.method == "GET":
        return ConteoForm(initial={"envio": uuid4()}), None, None
    form = ConteoForm(request.POST)
    if form.is_valid():
        datos = form.cleaned_data
        try:
            if request.POST.get("paso") == "guardar":
                movimiento = servicios.registrar_conteo(**datos)
                if movimiento:
                    messages.success(request, "Ajuste guardado. El saldo disponible de Caja se actualizó.")
                else:
                    messages.success(request, "El saldo coincide con el conteo.")
                return form, None, redirect("web:caja")
            revision = servicios.comparar_conteo(datos["caja"], datos["contado"])
            return form, revision, None
        except (ValidationError, ReglaDeNegocioError) as error:
            _avisar_error(request, error)
    return form, None, None


@login_required
def caja(request):
    tipo, form_movimiento, respuesta = _formulario_movimiento_manual(request)
    revision_conteo = None
    if tipo == "conteo":
        form_movimiento, revision_conteo, respuesta = _revisar_conteo(request)
    if respuesta is not None:
        return respuesta
    sin_saldo_inicial = [c for c in CAJAS_PRINCIPALES if not servicios.tiene_saldo_inicial(c)]

    if request.method == "POST" and request.POST.get("accion") == "saldo_inicial":
        form = SaldoInicialForm(request.POST, cajas=sin_saldo_inicial)
        if form.is_valid():
            datos = form.cleaned_data
            try:
                servicios.cargar_saldo_inicial(datos["caja"], datos["monto"], datos["nota"])
            except (ValidationError, ReglaDeNegocioError) as error:
                _avisar_error(request, error)
            else:
                messages.success(request, f"Listo: el saldo inicial de {NOMBRE_CAJA[datos['caja']]} es {pesos(datos['monto'])}.")
                return redirect("web:caja")
    else:
        form = SaldoInicialForm(cajas=sin_saldo_inicial)

    filtro = request.GET.get("caja", "")
    movimientos = MovimientoCaja.objects.all()
    if filtro in NOMBRE_CAJA:
        movimientos = movimientos.filter(caja=filtro)
    else:
        filtro = ""

    saldos = servicios.saldos()
    return render(request, "web/caja/caja.html", {
        "efectivo": saldos["efectivo"],
        "digital": saldos["digital"],
        "digital_total": saldos["digital"] + saldos["senas_digital"],
        "senas_efectivo": saldos["senas_efectivo"],
        "senas_digital": saldos["senas_digital"],
        "senas_total": saldos["senas_efectivo"] + saldos["senas_digital"],
        "movimientos": movimientos[:CANTIDAD_MOVIMIENTOS],
        "filtro": filtro,
        "cajas": CAJA_CHOICES,
        "form_saldo_inicial": form if sin_saldo_inicial else None,
        "form_movimiento": form_movimiento,
        "tipo_movimiento": tipo,
        "accion_movimiento": ACCIONES_CAJA.get(tipo),
        "revision_conteo": revision_conteo,
        "manuales": TIPOS_MANUALES,
    })


@login_required
def movimiento_detalle(request, numero):
    movimiento = get_object_or_404(MovimientoCaja.objects.select_related("venta", "pago"), pk=numero)
    contraparte = movimiento.contraparte_pase
    es_pago_fiado = bool(movimiento.venta_id and movimiento.venta.fiada and movimiento.pago_id)
    se_puede_editar = not movimiento.anulado and (movimiento.tipo in TIPOS_MANUALES or contraparte is not None)
    se_puede_anular = se_puede_editar or (not movimiento.anulado and (movimiento.tipo == "ajuste" or es_pago_fiado))
    form_corregir = CorregirMovimientoForm(tipo=movimiento.tipo,
                                          initial={"monto": movimiento.monto_absoluto, "nota": movimiento.nota})
    form_anular = AnularMovimientoForm()

    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "corregir" and se_puede_editar:
            form_corregir = CorregirMovimientoForm(request.POST, tipo=movimiento.tipo)
            if form_corregir.is_valid():
                datos = form_corregir.cleaned_data
                try:
                    servicios.corregir_movimiento(movimiento, datos["monto"], datos["nota"])
                except (ValidationError, ReglaDeNegocioError) as error:
                    _avisar_error(request, error)
                else:
                    messages.success(request, f"Corregido: «{movimiento.descripcion}» ahora es {pesos(datos['monto'])}. "
                                              "El valor anterior quedó en el historial.")
                    return redirect("web:movimiento_caja", numero=movimiento.pk)
        elif accion == "anular" and se_puede_anular:
            form_anular = AnularMovimientoForm(request.POST)
            if form_anular.is_valid():
                try:
                    motivo = form_anular.cleaned_data["motivo"]
                    if es_pago_fiado:
                        servicios.anular_cobro_de_fiado(movimiento.pago, motivo)
                    else:
                        servicios.anular_movimiento(movimiento, motivo)
                except (ValidationError, ReglaDeNegocioError) as error:
                    _avisar_error(request, error)
                else:
                    messages.success(request, f"Anulado: «{movimiento.descripcion}» ya no suma en la caja. Queda tachado y en el historial.")
                    return redirect("web:caja")

    return render(request, "web/caja/movimiento.html", {
        "movimiento": movimiento,
        "se_puede_editar": se_puede_editar,
        "se_puede_anular": se_puede_anular,
        "contraparte": contraparte,
        "es_pago_fiado": es_pago_fiado,
        "form_corregir": form_corregir,
        "form_anular": form_anular,
        "cambios": movimiento.cambios.all(),
    })


PERIODOS = [("hoy", "Hoy"), ("semana", "Últimos 7 días"), ("mes", "Este mes"), ("todo", "Todo")]
CANTIDAD_HISTORIAL = 300


@login_required
def historial(request):
    area = request.GET.get("area", "")
    periodo = request.GET.get("periodo", "semana")
    cambios = Cambio.objects.select_related("movimiento_caja__venta")
    if area in dict(AREA_CHOICES):
        cambios = cambios.filter(area=area)
    else:
        area = ""
    ahora = timezone.localtime()
    desde = {
        "hoy": ahora.replace(hour=0, minute=0, second=0, microsecond=0),
        "semana": ahora - timedelta(days=7),
        "mes": ahora.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
    }.get(periodo)
    if desde is not None:
        cambios = cambios.filter(fecha__gte=desde)
    elif periodo != "todo":
        periodo = "semana"
        cambios = cambios.filter(fecha__gte=ahora - timedelta(days=7))
    return render(request, "web/historial.html", {
        "dias": _por_dia(cambios[:CANTIDAD_HISTORIAL]),
        "area": area, "areas": AREA_CHOICES,
        "periodo": periodo, "periodos": PERIODOS,
    })


def _por_dia(cambios):
    """[(día, [cambios de ese día]), …], del más nuevo al más viejo. El día es el de Argentina
    (TIME_ZONE): agrupar con la fecha guardada en UTC pondría lo de la noche en el día siguiente."""
    dias = []
    for cambio in cambios:
        dia = timezone.localtime(cambio.fecha).date()
        if not dias or dias[-1][0] != dia:
            dias.append((dia, []))
        dias[-1][1].append(cambio)
    return dias
