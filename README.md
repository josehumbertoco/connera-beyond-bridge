# Connera Beyond Bridge

Add-on de Home Assistant para leer inversores Connera Beyond por la red local, sin nube.

**Instalar:** Ajustes → Apps → Instalar app → menú ⋮ → Repositorios → agrega la URL de este repositorio. Después escribe la IP de tu inversor en **Configuración**.

La guía completa está en [DOCS.md](connera_beyond_bridge/DOCS.md).

**Publicar una versión:** cambia `version` en `connera_beyond_bridge/config.yaml`, agrega la entrada en `CHANGELOG.md` y súbelo a `main`.

**Pruebas:** `pip install pytest pyyaml paho-mqtt==2.1.0 && pytest`

Licencia [MIT](LICENSE). Proyecto independiente, sin relación con Connera. Probado solo con el modelo BEYOND5KM2/2.
