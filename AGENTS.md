# Desarrollo con asistentes de IA

Lee el [README](README.md) para instalar, ejecutar y probar el proyecto. El código y la documentación describen el estado actual; los [bocetos](bocetos/main_notes.md) describen funcionalidades futuras.

## Mapa del proyecto

- [`app.py`](app.py): consola Flask en `/`, catálogo de referencia en `/catalogo` y nombre del sitio en `/site`. Las órdenes mutan el estado mediante POST autenticado con un token de sesión; el navegador muestra el estado, no calcula la física.
- [`service/agency.py`](service/agency.py), [`service/orbits.py`](service/orbits.py) y [`service/game_store.py`](service/game_store.py): reglas de agencia, propagación orbital y persistencia SQLite. Las escrituras del reloj y las órdenes se serializan sobre la misma partida.
- [`service/parts.py`](service/parts.py): registro de componentes, fuentes y métricas de juego que usan el diseñador, la simulación y el [catálogo web](web_site/catalog.py).
- [`server.py`](server.py): API de prueba separada; la partida no depende de ella.
- [`config/__init__.py`](config/__init__.py): ajustes compartidos de arranque. Los distintos puertos permiten ejecutar la web y la API a la vez.

## Qué mantener al hacer cambios

- Un clon limpio debe arrancar sin configuración privada. Declara los ajustes en [`config/__init__.py`](config/__init__.py); por ejemplo, cambia `WEB_PORT` allí, no mediante variables de entorno ni archivos `.env`. Mantén ambos lanzadores en `127.0.0.1` y sin depurador por defecto.
- El filtro se resuelve en Flask. `/catalogo?category=primeras-etapas` muestra solo primeras etapas y `/catalogo` muestra todas las piezas. Usa identificadores estables para categorías y piezas: los diseños guardan estos últimos. Si se retira una pieza, no reasignes su ID a otra; los vuelos ya programados tienen su propio plan persistido.
- El reloj y los eventos usan segundos simulados, aunque el formulario presente minutos u horas. No compruebes colisiones solo en el extremo de un salto: divide el avance en hitos, examina el intervalo y vuelve a comprobar al insertar nuevos objetos. Usa la misma propagación en la evaluación y durante el vuelo.
- El visor de Planificación recibe posiciones desde [`service/orbital_view.py`](service/orbital_view.py) a través del POST existente de `/reloj`: usa `Orbit.position` para los objetos de agencia y [`service/celestial.py`](service/celestial.py) para los cuerpos naturales. La fecha es la época UTC más `utc_start` y el tiempo simulado; abrir una partida no recalcula su fecha inicial. El cliente proyecta las posiciones y no interviene en la simulación.
- Trata cada turno de bot como un hito de ese mismo reloj, no como una tarea programada en tiempo real. Por ejemplo, una orden de lanzamiento de un bot debe pasar por `action(..., actor=...)`, con las mismas reglas de coste, capacidad y encuentro que la del jugador. La consola decide quién es el jugador en el servidor; no aceptes el `actor` de un formulario.
- La quiebra es otro hito del reloj. Una agencia con `closed_at` sigue en `agencies` y conserva sus objetos, pero no paga, no decide y no puede usar `action`. `controller == "human"` identifica la cartera; `state["player"]` identifica solamente la agencia al mando. Usa esta última para permisos operativos y para distinguir objetos propios de ajenos. El contexto que manda la página solo detecta órdenes obsoletas; no selecciona el actor. `obj["owner"]` puede ser distinto del dueño de `obj["mission"]` tras una compra: el control depende del primero y el coste original se lee de la misión.
- Usa [las funciones de cálculo](service/calculations.py) tanto en las evaluaciones de la consola como en las de los bots. Ollama solo recibe métricas calculadas y puede devolver un ID de opción; vuelve a validar la opción con el estado del turno actual. No esperes llamadas a Ollama con la transacción de SQLite abierta.
- Si cambias el prompt o los datos que recibe el modelo en [`service/bot_decisions.py`](service/bot_decisions.py), mide el efecto con `python -m tools.evaluate_bots` (necesita Ollama) y copia el texto de `SYSTEM` en el [Modelfile](Modelfile). Los fallos ocasionales de los bots se regulan con la temperatura en `config`, no con instrucciones para equivocarse. Mantén el resumen corto: con las métricas en bruto, el modelo ignoraba a los rivales y tardaba más que un turno a 1000×.
- Mantén la interfaz en español e indica explícitamente qué funciones siguen pendientes. No uses diálogos de prueba ni inventes datos de juego para aparentar que una función está disponible.
- No versionar secretos, configuración local ni entornos virtuales. Añade o ajusta una prueba de regresión cuando cambie el comportamiento observable.

## Verificación

Con el intérprete del entorno virtual, ejecuta `python -m pip check` y `python -m unittest discover -s tests -v` desde la raíz. Las pruebas usan el cliente de Flask y no levantan servidores ni necesitan servicios externos. Si cambias la interfaz, comprueba también la navegación con teclado y las vistas estrechas.
