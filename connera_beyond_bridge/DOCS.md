# Connera Beyond Bridge (local)

El inversor entrega cada 10 minutos sus reportes al módulo WiFi, y el módulo los copia a quien esté conectado al puerto TCP 8899. Este bridge los escucha y los publica en MQTT. No necesita internet ni el portal de Connera para funcionar.

## Requisitos

- Mosquitto y la integración MQTT de Home Assistant.
- Módulo WiFi en modo `TCP-Server`, puerto `8899` (valor de fábrica).
- IP reservada para el inversor en el router.

## Configurar

`inverter_host` es obligatorio: el add-on no inicia hasta que lo llenes.

1. Busca en tu router el módulo WiFi del inversor y copia su IP. Suele aparecer con el nombre del fabricante **High-Flying** o `HF-LPB100`.
2. Abre esa IP en el navegador. En **Other Setting** confirma `TCP-Server` y el puerto. No guardes cambios si ya coinciden.
3. Ajusta `mppt_channels` a las entradas que tengan paneles.
4. Opcional: `price_per_kwh` para calcular ingresos.

Cada instalación del add-on atiende un solo inversor.

## Compatibilidad

Probado solo con **BEYOND5KM2/2** monofásico, firmware `MX010201R`. Otros modelos Beyond podrían usar el mismo formato, pero no está comprobado. Si el tuyo manda algo distinto, el log dirá `Lectura descartada` y la trama quedará en `/share/connera_beyond/captura.log`. **Ese archivo incluye tu número de serie: bórralo antes de compartirlo.**

## Migrar desde la 1.x

1. Detén el add-on anterior y desactiva **Iniciar en el arranque**. Los dos publican en los mismos tópicos y no deben correr a la vez.
2. Instala este, configura `inverter_host` y, si usabas `income_total`, `price_per_kwh`. Después inícialo.
3. Espera hasta 10 minutos con sol. El log debe mostrar `Lectura: ... W CA`.
4. Conserva el anterior detenido hasta comprobar que todo funciona. Para volver atrás, detén este e inicia el otro.

Si el panel de Energía usa `energy_total_kwh`, la primera lectura sumará de golpe la energía de los días sin datos. Se corrige en **Herramientas para desarrolladores → Estadísticas**.

## Estados

| `inverter_online` | `data_stale` | Significado |
|---|---|---|
| on | off | Lecturas al día |
| off | off | Noche normal o esperando la primera lectura |
| off | on | Se perdió la señal, o el módulo responde sin mandar lecturas |

## Fallas

El manual de Connera nombra diez alarmas: sobrevoltaje de red, bajo voltaje de red, falla de frecuencia, sobrevoltaje y bajo voltaje del arreglo FV, resistencia de aislamiento anormal, corriente residual anormal, arreglo FV anormal, polaridad incorrecta y arco eléctrico. **No publica códigos ni cómo viajan por el puerto 8899**, así que `alarm_active` queda como desconocido.

Mientras tanto, el bridge avisa por síntomas:

| Entidad | Detecta |
|---|---|
| `production_problem` | Un MPPT en `idle_voltage` o más y 0 W durante 4 lecturas (unos 40 min) |
| `data_stale` | Se perdió la señal mientras generaba, o no volvió por la mañana |
| `status_raw`, `interval_status_raw` | Cambios en los campos sin identificar |
| `unknown_frame` | Un tipo de reporte que no se conocía |

No detecta una falla que apenas reduzca la producción, ni dice la causa. **No sustituye las protecciones del inversor ni la revisión del LED o de la app.**

Todo lo nuevo queda en `/share/connera_beyond/captura.log`. Con una falla real, compara su hora con el evento del portal o de la app para identificar el código.

### Automatización de aviso

Para recibirlo en el teléfono, cambia la acción por tu servicio `notify.mobile_app_...`.

```yaml
alias: Inversor - posible falla
triggers:
  - trigger: state
    entity_id:
      - binary_sensor.inversor_connera_beyond_connera_production_problem
      - binary_sensor.inversor_connera_beyond_connera_data_stale
    to: "on"
  - trigger: state
    entity_id: sensor.inversor_connera_beyond_connera_unknown_frame
    not_to: ["unknown", "unavailable"]
    not_from: ["unavailable"]
actions:
  - action: persistent_notification.create
    data:
      title: Revisar inversor solar
      message: "{{ trigger.to_state.name }}: {{ trigger.to_state.state }}"
```

## Escalas

Deducidas de lecturas reales y verificadas con V × I, la energía acumulada y los valores del portal; no provienen de documentación de Connera.

| Campo | Contenido |
|---|---|
| `NOW_INFO` | Potencia CA, 0.1 W |
| `TODAY_INFO` | Energía del día, Wh |
| `TOTAL_INFO` | Energía total, 0.1 kWh; tiempo de operación, minutos |
| `DC_INFO` | Por MPPT: 0.1 V, 0.01 A, 0.1 W |
| `AC_INFO` | Por fase: 0.1 V, 0.01 A, 0.1 W, 0.01 Hz; después temperatura en °C y campos sin identificar |

Lo anterior llega en `/post_pvi_2.php`. El reporte breve, `/post_pvi_1.php`, trae en `AC_INFO` la marca de tiempo, una potencia en unidades de 0.005 W (parece el promedio de los últimos 10 minutos) y cuatro campos sin identificar. El bridge no usa esa potencia.

La hora que escribe el inversor puede estar desfasada; el bridge usa la de Home Assistant.
