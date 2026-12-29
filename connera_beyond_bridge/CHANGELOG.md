# Changelog

## 2.0.0

- Lectura 100 % local por TCP 8899. Ya no usa el portal, el JWT, los `sign` ni la contraseña de Connera.
- Todo es configurable: IP o nombre del inversor (obligatorio), puerto, MPPT, precio y umbrales.
- El modelo y el firmware se leen del propio inversor.
- El bridge solo escucha; nunca envía datos al inversor.
- Toma las credenciales de MQTT de Home Assistant.
- Conserva los `unique_id` y tópicos de la 1.x, así que las entidades mantienen su nombre e historial.
- De noche publica 0 en las mediciones eléctricas. Si se pierde la señal con el inversor generando, quedan como no disponibles.
- `energy_today_kwh` publica 0 en lugar de quedar vacío y se reinicia a medianoche.
- `alarm_active` queda como desconocido: el campo de alarma del protocolo local no está identificado.
- `production_problem` avisa si los paneles tienen voltaje y el inversor no genera durante unos 40 minutos.
- Guarda en `/share/connera_beyond/captura.log` cualquier trama o estado que no haya visto antes.
- Otras entidades nuevas: `inverter_online`, `status_raw`, `interval_status_raw` y `unknown_frame`.
- Sin fuente local, quedan como no disponibles: `wifi_strength` y los MPPT que excedan `mppt_channels`.
