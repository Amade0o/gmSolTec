"""Formularios de la pantalla Caja. Solo leen lo que se escribe: las reglas están en
negocio/servicios/caja.py."""
from decimal import Decimal

from django import forms

from negocio.models import CAJA_CHOICES, CAJAS_PRINCIPALES

NOMBRE_CAJA = dict(CAJA_CHOICES)
CAJAS_DISPONIBLES = [("", "Elegí una caja")] + [(caja, NOMBRE_CAJA[caja]) for caja in CAJAS_PRINCIPALES]


def _monto(label, ayuda="", minimo="0.01"):
    return forms.DecimalField(
        label=label, help_text=ayuda, max_digits=12, decimal_places=2, min_value=Decimal(minimo),
        widget=forms.NumberInput(attrs={"inputmode": "decimal", "step": "0.01", "placeholder": "Ej.: 150000"}))


class SaldoInicialForm(forms.Form):
    caja = forms.ChoiceField(label="Caja")
    monto = _monto("¿Cuánto hay?", "Lo que hay hoy en esa caja, contado o mirado en la app del banco.")
    nota = forms.CharField(label="Nota (opcional)", max_length=300, required=False)

    def __init__(self, *args, cajas=CAJAS_PRINCIPALES, **kwargs):
        """cajas: las que todavía no tienen saldo inicial."""
        super().__init__(*args, **kwargs)
        self.fields["caja"].choices = [(c, NOMBRE_CAJA[c]) for c in cajas]


def _detalle_movimiento(tipo):
    if tipo == "compra_mercaderia":
        return forms.CharField(label="Proveedor", max_length=300)
    return forms.CharField(label="Nota (opcional)", max_length=300, required=False)


class CorregirMovimientoForm(forms.Form):
    monto = _monto("Monto correcto", "Escribilo en positivo: si es una salida, el sistema ya sabe que resta.")
    nota = _detalle_movimiento(None)

    def __init__(self, *args, tipo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["nota"] = _detalle_movimiento(tipo)


class MovimientoManualForm(forms.Form):
    caja = forms.ChoiceField(label="Caja", choices=CAJAS_DISPONIBLES)
    monto = _monto("Monto")
    nota = _detalle_movimiento(None)
    envio = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, tipo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["nota"] = _detalle_movimiento(tipo)


class SalidaForm(MovimientoManualForm):
    field_order = ["motivo", "caja", "monto", "nota", "envio"]
    motivo = forms.ChoiceField(label="Motivo", choices=[
        ("", "Elegí un motivo"), ("retiro", "Retiro personal"), ("gasto", "Gasto del negocio"),
    ])


class PaseForm(forms.Form):
    origen = forms.ChoiceField(label="Sale de", choices=CAJAS_DISPONIBLES)
    destino = forms.ChoiceField(label="Entra en", choices=CAJAS_DISPONIBLES)
    monto = _monto("Monto")
    nota = _detalle_movimiento(None)
    envio = forms.UUIDField(widget=forms.HiddenInput)


class ConteoForm(forms.Form):
    caja = forms.ChoiceField(label="Caja", choices=CAJAS_DISPONIBLES)
    contado = _monto("¿Cuánto hay?", minimo="0")
    nota = _detalle_movimiento(None)
    envio = forms.UUIDField(widget=forms.HiddenInput)
    esperado = forms.DecimalField(max_digits=20, decimal_places=2, required=False, widget=forms.HiddenInput)
    reserva = forms.DecimalField(max_digits=20, decimal_places=2, required=False, widget=forms.HiddenInput)


class AnularMovimientoForm(forms.Form):
    motivo = forms.CharField(label="¿Por qué se anula? (opcional)", max_length=200, required=False,
                             widget=forms.TextInput(attrs={"placeholder": "Ej.: lo cargué dos veces"}))
