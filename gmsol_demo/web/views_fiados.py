"""Saldos pendientes de clientes y su cobro."""
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render

from negocio import servicios
from negocio.models import Cliente, OrdenTrabajo, Venta

from .forms import CobroPendienteForm
from .templatetags.formato import pesos
from .views import PREFETCH_ORDEN, _avisar_error, _buscar_clientes


@login_required
def me_deben(request):
    q = request.GET.get("q", "").strip()
    cliente_id = request.GET.get("cliente", "")
    cliente = get_object_or_404(Cliente, pk=cliente_id) if cliente_id.isdigit() else None
    ventas = Venta.objects.filter(fiada=True).select_related("cliente", "orden_trabajo").prefetch_related(
        "pagos", "orden_trabajo__pagos", "orden_trabajo__devoluciones",
    ).order_by("fecha", "pk")
    ordenes = OrdenTrabajo.objects.filter(venta__isnull=True).select_related("cliente", "venta").prefetch_related(
        *PREFETCH_ORDEN,
    ).order_by("fecha_recepcion", "pk")
    if q:
        clientes = _buscar_clientes(q)
        ventas = ventas.filter(cliente__in=clientes)
        ordenes = ordenes.filter(cliente__in=clientes)
    if cliente:
        ventas = ventas.filter(cliente=cliente)
        ordenes = ordenes.filter(cliente=cliente)
    fiados = [(venta, venta.monto_adeudado) for venta in ventas]
    pendientes = [(orden, orden.monto_adeudado) for orden in ordenes]
    fiados = [(venta, saldo) for venta, saldo in fiados if saldo > 0]
    pendientes = [(orden, saldo) for orden, saldo in pendientes if saldo > 0]
    return render(request, "web/fiados/lista.html", {
        "fiados": fiados, "pendientes": pendientes, "q": q, "cliente": cliente,
        "total_fiados": sum(saldo for _, saldo in fiados),
        "total_ordenes": sum(saldo for _, saldo in pendientes),
    })


@login_required
def fiado_cobrar(request, numero):
    venta = get_object_or_404(Venta.objects.select_related("cliente", "orden_trabajo"), pk=numero, fiada=True)
    return _cobrar(request, venta, servicios.cobrar_fiado, entregado=True)


@login_required
def orden_pendiente_cobrar(request, numero):
    orden = get_object_or_404(OrdenTrabajo.objects.select_related("cliente", "venta"), pk=numero, venta__isnull=True)
    return _cobrar(request, orden, servicios.cobrar_pendiente_de_orden, entregado=False)


def _cobrar(request, operacion, cobrar, *, entregado):
    pendiente = operacion.monto_adeudado
    if request.method == "GET" and pendiente <= 0:
        messages.info(request, "Ya no hay saldo pendiente.")
        return redirect("web:me_deben")
    form = CobroPendienteForm(
        request.POST if request.method == "POST" else None,
        initial={"monto": pendiente, "envio": uuid4()},
    )
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data.copy()
        try:
            pago = cobrar(operacion, datos.pop("metodo_pago"), **datos)
        except (ValidationError, servicios.ReglaDeNegocioError) as error:
            _avisar_error(request, error)
        else:
            destino = ("Caja disponible" if entregado else "Señas")
            messages.success(request, f"Cobro de {pesos(pago.monto)} registrado en {destino}.")
            return redirect("web:me_deben")
    return render(request, "web/fiados/cobrar.html", {
        "operacion": operacion, "pendiente": pendiente, "entregado": entregado, "form": form,
    })
