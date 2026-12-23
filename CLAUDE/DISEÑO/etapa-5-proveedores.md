# Compras y proveedores

**Estado** · Propuesta para revisar con el desarrollador y el dueño. El plan ubica la ficha de Proveedores y la cuenta corriente en la etapa 5, después de la versión final. El registro básico de pagos ya existe en Caja y la entrada de mercadería está prevista en el 4.4.

La [consigna](../NOTAS_PERSONALES/consigna.md) pide saber a quién, cuándo y por qué medio se pagó. También distingue proveedores que dan cuenta corriente, como Moji, de otros que cobran al momento, como Sonic. Las [decisiones de diseño](casos_puntuales_diseño.md#19-se-registran-las-compras-a-proveedores-o-solo-los-pagos) confirman que se registran tanto las compras como los pagos. El [BPMN actual](../BPMN%20Y%20MODELO/BPMN.md) cubre venta y reparación. El proceso de compra a proveedores queda por diseñar.

## 1. Caja con menos botones

**Registrar salida** reúne el retiro personal y el gasto del negocio desde el 4.3. El dueño elige qué pasó y completa una sola vez la caja, el monto y, si quiere, una nota.

| Motivo | Ejemplo | Cómo figura |
|---|---|---|
| Retiro personal | Saqué plata para un gasto de la casa | Retiro del dueño |
| Gasto del negocio | Pagué internet del local | Gasto del negocio |

Los dos usan el mismo formulario y el mismo control de saldo. Mantener el motivo permite separar lo que el dueño se lleva de lo que cuesta operar el local. Se conservan los tipos y el historial existentes.

**Pago de mercadería** se abre desde el submenú de **Registrar salida** y pide el proveedor en texto libre. Cuando exista Proveedores, ese acceso y el botón de la ficha abrirán **el mismo formulario de pago**. Desde la ficha el proveedor ya estará elegido. Desde una compra también quedará elegida la compra.

## 2. Qué habrá en Proveedores

- **Listado** con buscador, nombre, si trabaja con cuenta corriente y cuánto queda por pagar según lo registrado.
- **Ficha** con contacto si hace falta, compras, pagos y saldo pendiente. Una compra muestra sus pagos, y un pago permite abrir su movimiento de Caja.
- **Registrar compra** para anotar qué se compró, cantidades, costo de ese momento, fecha y proveedor. Agregar una referencia de factura o remito solo si el dueño la necesita para encontrar la compra.
- **Registrar pago** para elegir monto y Efectivo o Digital, con la fecha en que salió la plata. Si el dueño confirma que usa más de un medio dentro de Digital y quiere distinguirlos, guardar ese detalle en el mismo pago.

La cuenta corriente muestra cuánto **le debemos al proveedor**. La sección **Me deben** de clientes sigue mostrando lo que **nos deben** por fiados. Los totales de compras, pagos y deuda se consultan por separado.

## 3. Registrar cada hecho una sola vez

| Qué pasó en el local | Qué registra el programa |
|---|---|
| Recibió mercadería y pagó en el momento | Una carga con **Pagar ahora** guarda la compra, la entrada de stock y el egreso de Caja juntos. La compra queda pagada. |
| Recibió mercadería y quedó debiendo | Se guarda la compra y entra la mercadería al stock. El importe pendiente aparece en Proveedores. Caja conserva su saldo. |
| Pagó parte de una compra más tarde | **Registrar pago** crea un egreso en la caja elegida y reduce lo pendiente de esa compra. La cantidad en stock sigue igual. |
| Ese pago ya figuraba en Caja | **Vincular pago existente** le asigna el proveedor y la compra confirmados. Conserva el movimiento original y su importe. |

Ejemplo de cuenta corriente. Llegan 10 cargadores por $100.000. Entran 10 unidades y queda una deuda de $100.000. Una semana después se transfieren $40.000. Digital baja $40.000 y quedan $60.000 pendientes. En la ficha aparecen la compra y el pago con sus fechas.

### Cómo guardar los datos con Django y SQLite

- **Compra** conserva el proveedor, las líneas con cantidad y costo del momento, y su importe. Las entradas de stock reutilizan los movimientos del 4.4 y quedan vinculadas a la compra.
- **Pago** se representa con el movimiento de Caja. Para la primera versión, la relación al proveedor y, cuando corresponda, a la compra puede ir en ese mismo registro. El monto, la fecha y la caja se guardan una vez. Los cobros de clientes y las devoluciones conservan sus modelos actuales.
- **Saldo** es el total de compras vigentes menos sus pagos aplicados y vigentes. Un pago anterior sin compra vinculada figura como **Sin asignar**. Para aplicarlo, la compra debe pertenecer al mismo proveedor y tener saldo suficiente. Revisar el circuito antes de admitir anticipos o un solo pago repartido entre varias compras.
- **Correcciones** de un pago vinculado se hacen desde su detalle en Proveedores, accesible desde Caja, mediante el mismo servicio. Si se anula un pago cargado por error, vuelve el dinero disponible y reaparece lo adeudado en la misma transacción. Si el proveedor devuelve plata de verdad, se registra el ingreso real. La anulación de una compra debe revisar sus pagos y el stock asociado antes de cambiar nada.
- **Controles** compartidos desde cualquier acceso. Validar saldo disponible, dejar Señas reservada, evitar reenvíos duplicados y guardar historial junto al cambio. Si se registra compra y pago juntos y algo falla, se revierte la operación completa.

## 4. Orden de implementación

| Momento | Entrega y prueba de aceptación |
|---|---|
| **4.3 · Caja** ✅ | Un formulario de salida para retiro y gasto. Ambos descuentan una vez y conservan su motivo. El pago de mercadería conserva el acceso actual y pide el proveedor como texto. |
| **4.4 · Stock** | Registrar las unidades que entraron. Si la plata ya salió y se anotó en Caja, la entrada de stock conserva el saldo de Caja. |
| **5.1 · Ficha y pagos** | Crear la ficha y cambiar el texto libre por la selección de proveedor para pagos nuevos. Abrir el mismo pago desde ambas pantallas. Poder asociar movimientos anteriores confirmando el proveedor, conservando el nombre original en el historial. Comparar los saldos antes y después de asociarlos. |
| **5.2 · Compras y cuenta corriente** | Probar compra pagada, compra a cuenta, pago parcial y anulación de un pago. Verificar que el reenvío o un error de saldo no deje pagos, compras ni entradas de stock duplicados o a medio guardar. |

Para empezar con deudas reales anteriores al sistema, relevar con el dueño qué saldo corresponde a cada proveedor en la fecha de corte. Definir la carga inicial antes de importar datos. Una deuda anterior se incorpora como deuda identificada, sin repetir compras, pagos ni movimientos de stock ya contemplados en la apertura.

## 5. Validar antes de programar Proveedores

**Pendiente de análisis** · Evaluar si la ficha del proveedor debería ofrecer un menú de adquisición para cargar varios productos y cantidades en una misma operación. Revisar si hace falta dar de alta productos nuevos desde ahí, cómo se confirma una recepción parcial y cómo se reutilizan el movimiento de stock y el pago existente. La carga individual actual sigue disponible.

1. Cuando tu papá transfiere a un proveedor con cuenta corriente, ¿paga una compra puntual o manda un importe que cubre varias? Pedirle un ejemplo de Moji. Esa respuesta decide si alcanza con vincular el pago a una compra.
2. ¿Cuándo suelen coincidir pedido, recepción, comprobante y pago? Si paga por adelantado o recibe por partes, relevar esos casos antes de elegir cuándo cargar la deuda y cuándo sumar stock.
3. ¿Qué mira para controlar la deuda de hoy? Confirmar la referencia que usa para identificar cada compra, si necesita vencimientos y con qué registro va a verificar el saldo inicial.

Fuentes complementarias · [Primeras notas del dueño](../NOTAS_PERSONALES/primerasnotas.txt), [decisiones de Caja y stock](etapa-4-caja.md), [plan del proyecto](../MODULOS/0_Plan.md).
