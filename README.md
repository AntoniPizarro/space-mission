# Space Mission

Simulador local de gestión de una agencia espacial. Toda la partida se controla desde una sala de operaciones con formularios, tablas y telemetría, sin necesitar una vista 3D. La partida se guarda automáticamente en `instance/agency.sqlite3`.

## Instalación y ejecución

Se necesita **Python 3.11 o posterior**. En Windows, los scripts usan el lanzador `py` para crear el entorno virtual. No hacen falta Node.js, una base de datos ni un archivo de configuración privado.

**Windows (PowerShell):**

```powershell
.\install_requirements.cmd
.\SpaceMission.cmd
```

**Linux y macOS:**

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Abre <http://127.0.0.1:5000>. La web funciona por sí sola. Para arrancar la API de prueba, ejecuta `.\RUN_SERVER.cmd` en Windows o `python server.py` desde el entorno virtual en Linux o macOS, en otra terminal. Su ruta `/` responde en <http://127.0.0.1:5500>.

Todos los ajustes se editan en [el módulo `config`](config/__init__.py), sin variables de entorno ni archivos `.env`. Si un puerto está ocupado, cambia `WEB_PORT` o `API_PORT` por un entero disponible y reinicia el proceso. `GAME_DATABASE` controla dónde se guarda la partida; usa una ruta absoluta para que no dependa de la carpeta desde la que se inicie la aplicación.

Por defecto, los lanzadores escuchan en `127.0.0.1` y no activan el depurador. Son para desarrollo local, no para producción.

## Primera misión

En una partida nueva solo está disponible la fundación de tu agencia. Elige un nombre, un logo de la cuadrícula y un color y, si quieres, añade una sede y un lema. La primera agencia es gratuita y empieza con 500 000 §, suficiente para unas diez órbitas con Electron sin contar nóminas. Puedes cambiar la identidad en **Agencia → Identidad** sin perder presupuesto ni misiones.

1. En **Vehículos**, combina una primera etapa, una etapa superior opcional y una carga útil. Como ejemplo, las dos etapas de Electron y CAPSTONE bastan para la órbita inicial del juego. El visor esquemático muestra cada pieza al seleccionarla, con datos documentados, enlace a la ficha original, puntos y coste simulado.
2. En **Planificación**, elige vuelo suborbital o inserción orbital. Evalúa el plan para ver coste, margen de rendimiento, horario y encuentros previstos. Si buscas una órbita, elige altitud, inclinación, nodo y fase; mantén el reloj en pausa para conservar el horario entre evaluación y autorización.
3. Programa el vuelo y sigue las etapas y la bitácora en **Control de misión**. Usa **Pausa**, **1×**, **5×**, **10×**, **50×**, **100×** o **1000×**. Los multiplicadores cambian cuánto tiempo simulado pasa por segundo de reloj, no las duraciones de las misiones. El juego no acumula tiempo sin una consola activa: un intervalo sin actualizaciones superior a cinco segundos devuelve el reloj a pausa.

El [catálogo](service/parts.py) reúne componentes de Rocket Lab, ESA y NASA. Los puntos y costes son de juego: el visor no está a escala y no certifica la compatibilidad de combinaciones reales. Las partidas anteriores conservan sus diseños retirados como referencia y sus vuelos programados o en curso no cambian. Para planificar nuevos vuelos, guarda un diseño con piezas actuales.

En **Planificación**, elige **Sistema solar · Sol** para ver la posición de los ocho planetas y los cinco planetas enanos, o elige un cuerpo para centrar la vista y ver los satélites de su catálogo. El selector incluye 460 lunas de la tabla de [JPL](https://ssd.jpl.nasa.gov/sats/elem/); no es un inventario de todos los asteroides, cometas y satélites conocidos. Arrastra para girar y usa **−/+** o **Ctrl + rueda** para aplicar un zoom limitado. Selecciona un marcador o un elemento de la lista para ver su ficha. En la vista terrestre, los círculos turquesa son propios, los rombos dorados son rivales, los cuadrados violetas son externos y los círculos grises huecos son de agencias inoperativas. Las misiones de agencia continúan limitadas a la Tierra.

La fecha del visor se muestra en UTC. El **01/01/2026 a las 00:00 UTC** es la época de referencia. Al fundar una partida nueva se guarda la hora UTC actual; una partida antigua sin fecha usa la época de referencia más el tiempo ya jugado. Las posiciones avanzan con el reloj de la partida y no con el tiempo transcurrido fuera del juego. El visor funciona sin servicios externos: usa [Astronomy Engine](https://github.com/cosinekitty/astronomy) para los planetas, Plutón, la Luna y las cuatro lunas galileanas; usa los [elementos osculantes de JPL SBDB](https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html) para los otros planetas enanos y los elementos medios de JPL para las demás lunas. Estos últimos son aproximaciones para visualización, no efemérides de navegación. La cartografía terrestre deriva de [Natural Earth 1:110m Land](https://github.com/nvkelso/natural-earth-vector/blob/v5.1.2/geojson/ne_110m_land.geojson).
4. Gestiona plantilla, nóminas y capacidad de operaciones. En **Acuerdos**, inscríbete en contratos, consulta qué agencias compiten y negocia alianzas. Asocia un contrato a un vuelo compatible y termina antes que los demás para cobrar. En el **Registro orbital** puedes consultar objetos de todas las agencias y ordenar la retirada de los tuyos.

## Cartera de agencias, quiebra y mercado

En **Agencia → Cartera de agencias** puedes fundar otra o elegir **Dirigir** en cualquier agencia operativa de tu cartera. Solo una está al mando. Las demás conservan su propio capital, personal, diseños, contratos, misiones y objetos. Mientras no las diriges, sus misiones y gastos siguen avanzando con el reloj compartido, pero no toman decisiones automáticas. Sus objetos se muestran como ajenos y cada agencia compite y negocia por separado, incluso frente a otras del mismo propietario.

La primera fundación es gratuita. Para ampliar la cartera, la agencia al mando aporta 500 000 §: 250 000 § se consumen en la fundación y 250 000 § pasan a la nueva. La agencia que financia conserva su actividad y no cierra por el cambio de mando. La partida se guarda con la nueva agencia al mando y el reloj en pausa.

Una agencia quiebra cuando su capital baja de cero. El reloj avisa cuando quedan menos de 48 horas simuladas de autonomía. Al quebrar se cancelan sus misiones, contratos y alianzas, pero sus satélites siguen en órbita, sin operatividad y con riesgo de colisión. Si quiebra la agencia al mando, el reloj se pausa y pasas a otra agencia operativa de tu cartera. Si no queda ninguna, puedes volver a fundar con 250 000 § netos de financiación inicial, en la misma partida. Los bots también pueden quebrar y no vuelven a fundar.

Los objetos de agencias inoperativas se compran en el **Registro orbital**. El precio parte del coste de lanzamiento y se reduce a la mitad por cada 90 días en órbita y por cada 168 horas de operación, de forma acumulada, hasta un mínimo del 10 %. Quien compra pasa a controlar el objeto y puede retirarlo, pero no reanuda la misión ni cobra su contrato. Cada bot puede tener un objeto comprado a la vez y solo compra si conserva 150 000 §.

El capital inicial, la inversión y los parámetros de precio están en [`config`](config/__init__.py).

## Agencias rivales

Cada agencia tiene su propio presupuesto, personal, diseños y cartera de misiones. **Aurora Orbital** busca vuelos suborbitales económicos y toma decisiones cada 2 horas simuladas; **Meridiano Espacial** se especializa en observación orbital, comprueba los encuentros y toma decisiones cada 3 horas simuladas. El primer turno de cada bot se cuenta desde el inicio de la partida o desde la migración de un guardado anterior. A 1000×, dos horas simuladas equivalen a unos siete segundos reales. En pausa no hay turnos nuevos.

Las agencias compiten por un único premio en cada ronda y comparten el espacio orbital. Se pueden enviar propuestas a los bots y responder a las suyas. Aurora acepta propuestas si el remitente dispone de al menos 40 000 §; Meridiano también exige que haya ganado algún contrato. Quien propone paga 10 000 § cuando se firma y ambos socios reciben un 10 % adicional en sus premios. Las partidas anteriores se convierten al formato multiagencia sin empezar de cero. La consola sigue siendo local, con un jugador humano; no implementa cuentas ni multijugador en red.

## Calculadoras y decisiones de los bots

- En **Planificación → Evaluar vuelo** puedes comparar un contrato antes de inscribirte. Verás el coste de lanzamiento, el gasto operativo durante la espera y el vuelo, el resultado con y sin premio, el resultado de esperar ese mismo tiempo, otros premios posibles, el plazo y la primera finalización rival prevista. Los premios son escenarios, no ingresos garantizados.
- En **Calculadoras → Encuentro orbital** puedes escoger dos objetos del registro, como Atlas-1 y el residuo Vela-3, y revisar de 1 a 168 horas. La consulta muestra cuándo se prevé un acercamiento o una colisión, si los hay; respeta las retiradas programadas y no modifica la partida.

Por defecto, `OLLAMA_MODEL` vale `None` y los bots deciden mediante reglas. Para crear su modelo local:

1. Descarga un GGUF y apunta a él la línea `FROM` del [Modelfile](Modelfile). El modelo recomendado es **Qwen3.5-4B** en Q4_K. Los pesos no se versionan.
2. Desde la raíz, ejecuta `ollama create space-mission-bot:latest -f Modelfile`.
3. Asigna `"space-mission-bot:latest"` a `OLLAMA_MODEL` en [el módulo `config`](config/__init__.py) y reinicia la web.

Ollama debe estar disponible en `127.0.0.1` en el puerto `OLLAMA_PORT` (11434 por defecto). `OLLAMA_TIMEOUT` ajusta el tiempo de espera y `OLLAMA_OPTIONS`, los parámetros de inferencia. El juego envía en cada consulta esos parámetros y el prompt de sistema de [`service/bot_decisions.py`](service/bot_decisions.py), que tienen prioridad sobre los del Modelfile.

Para medir un modelo con situaciones generadas por el motor, ejecuta:

```sh
python -m tools.evaluate_bots --model space-mission-bot:latest --rounds 8 --seed 3
```

Se considera acierto competir cuando ningún rival programado termina antes y esperar cuando alguno lo hace. Resultados en un i7-13700, solo con CPU y temperatura 0,3:

| Modelo | Acierta al competir | Acierta al esperar | Latencia mediana |
| --- | --- | --- | --- |
| Qwen3.5-4B Q4_K | 64/64 | 25/32 | 3,3 s |
| Qwen2.5-1.5B Q8_0 (`--rounds 4`) | 32/32 | 1/16 | 1,6 s |

El 1.5B compite casi siempre, haya o no un rival por delante. El 4B distingue ambos casos y a veces se equivoca, sin que el prompt se lo pida. Subir `temperature` en `OLLAMA_OPTIONS` aumenta esos errores; bajarla los reduce.

Python evalúa presupuesto, plazo, competencia, margen y encuentros. El modelo recibe un resumen y elige un identificador: esperar o competir con uno de los planes evaluados. No recibe acceso a funciones, no calcula órbitas y no ejecuta órdenes. La consulta se hace en segundo plano: al turno siguiente, el motor recalcula las opciones y descarta respuestas tardías, inválidas u obsoletas; en ese caso decide por reglas. La fuente de cada decisión asistida queda en la bitácora. La diplomacia y las retiradas rutinarias permanecen bajo reglas.

## Modelo de vuelo

- Un suborbital nominal dura **15 minutos simulados**, termina con recuperación y no deja objetos en órbita. Un intento orbital con margen insuficiente, sin etapa de inserción o con una órbita demasiado baja puede despegar, volver y terminar como fallido.
- Una inserción nominal tiene **10 minutos de ascenso** y **3 de inserción**. Las operaciones orbitales duran **1 a 168 horas** después de circularizar. El periodo se calcula con el radio y la gravedad terrestre: alrededor de **93 minutos a 420 km**. Una misión completada no retira automáticamente su satélite.
- Se comparan posiciones tridimensionales de órbitas circulares: misma altitud no equivale a misma posición. La evaluación examina al menos las primeras **24 horas en órbita** y avisa de pasos a **5 km** o menos. Un impacto se registra si los centros llegan a **100 m** o menos; ambos objetos se pierden y el reloj se pausa. Cambiar la fase, el plano o la hora de inserción puede evitar un encuentro. El catálogo inicial es ficticio, no usa seguimiento real.
- Las órbitas usan un modelo circular de dos cuerpos. Los perfiles de ascenso, el rendimiento, el umbral de colisión y la retirada son reglas de juego; no modelan aerodinámica, perturbaciones ni fragmentos.

## Pruebas y desarrollo con IA

Con el servidor parado o desde otra terminal, ejecuta estas comprobaciones desde la raíz. En Windows, usa `.\.venv\Scripts\python.exe` en lugar de `python` si no has activado el entorno virtual.

```sh
python -m pip check
python -m unittest discover -s tests -v
```

Las pruebas no necesitan servidores en ejecución. [GitHub Actions](.github/workflows/tests.yml) ejecuta las mismas comprobaciones en Windows y Linux. [AGENTS.md](AGENTS.md) explica la arquitectura, cómo modificar el catálogo y qué comprobar antes de entregar cambios. GitHub Copilot tiene su [propio punto de entrada](.github/copilot-instructions.md) a esa guía.

El [boceto de la ventana principal](bocetos/main_notes.md) documenta el diseño original. La API de prueba es independiente; la consola guarda la partida directamente en SQLite.

## Créditos

- [Creación de la barra superior de ventanas del cliente](https://www.youtube.com/watch?v=s0cpxPSN4k4)
- [Logotipo](https://icon-icons.com/es/icono/lanzamiento-de-proyectiles-espacio-nave-inicio/106797)