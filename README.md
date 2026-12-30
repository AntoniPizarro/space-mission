# Space Mission

**Space Mission** es un simulador web local de gestión espacial para un jugador. Funda y dirige tus propias agencias, diseña vehículos con piezas basadas en componentes reales y compite con tres agencias autónomas en un mundo compartido. Toda la gestión se hace desde una consola de operaciones, sin pilotaje manual ni necesidad de gráficos detallados.

- **Agencias:** presupuestos, plantilla, contratos, alianzas, quiebras y compraventa de objetos en órbita.
- **Vuelos:** compra de unidades y mercado entre agencias, planes editables y lanzamientos manuales o programados desde zonas terrestres compartidas.
- **Simulación:** reloj hasta 100 000×, vuelos suborbitales, órbitas por cuerpo, transferencias, sondas y comprobaciones de misión independientes.
- **Consola:** paneles adaptables al ancho de pantalla, color de la agencia al mando, mapa orbital en proyección 3D y cámara de lanzamiento.

La aplicación usa Python, Flask, SQLite y JavaScript en el navegador. Los bots usan utilidad determinista; Ollama solo interviene si lo solicitas en el evaluador independiente.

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

Abre <http://127.0.0.1:5000>. Es la única aplicación que ejecuta la simulación. [`server.py`](server.py) es un punto de arranque independiente para comprobar Flask: su única ruta `/` devuelve un texto fijo en <http://127.0.0.1:5500>. No es una API de juego, no accede a SQLite y no hace falta iniciarlo para jugar. Puedes arrancarlo con `.\RUN_SERVER.cmd` o `python server.py`.

Los ajustes de arranque se editan en [el módulo `config`](config/__init__.py), sin variables de entorno ni archivos `.env`. Reinicia el proceso correspondiente tras cambiar un ajuste. `WEB_PORT` y `API_PORT` deben ser puertos disponibles. `GAME_DATABASE` apunta por defecto a una ruta absoluta dentro del repositorio; usa también una ruta absoluta si la cambias. El ritmo del reloj, la agencia al mando y el progreso son estado de la partida, no ajustes de arranque.

Por defecto, los lanzadores escuchan en `127.0.0.1` y no activan el depurador. Son para desarrollo local, no para producción.

## Guardado y partida nueva

El progreso se guarda automáticamente en SQLite (`instance/agency.sqlite3` por defecto). Las escrituras del reloj y de las órdenes son atómicas y se serializan. SQLite usa WAL para que las lecturas puedan consultar la última versión confirmada mientras se escribe. Si se agota `SQLITE_BUSY_TIMEOUT` (5 s), la web responde que la partida está ocupada; la telemetría reintenta automáticamente. No se recomienda guardar en una unidad de red.

Una partida nueva tiene tres agencias rivales y **ningún satélite artificial, residuo ni sonda**. Los cuerpos naturales siguen en el mapa. Los guardados anteriores conservan sus objetos y sus vuelos ya pagados; los diseños existentes requieren comprar unidades para los vuelos nuevos.

Para empezar desde cero, detén la web y mueve la base configurada fuera de la carpeta de la partida. Si quedan archivos SQLite `-wal` o `-shm`, muévelos junto a la base, manteniendo sus nombres. Al volver a iniciar aparecerá la pantalla de fundación; conserva el guardado anterior si quieres recuperarlo.

## Primera misión

1. **Funda tu agencia.** Elige nombre, logo y color. La sede y el lema son opcionales. La primera fundación es gratuita y empiezas con 500 000 §.
2. **Prepara un lanzador y una carga.** En **Almacén de vehículos**, guarda un diseño con las dos etapas de Electron y compra una unidad. En **Diseñador de carga útil**, fabrica tu propio plano o compra la **Sonda de telemetría** o el **Cartógrafo y enlace** de catálogo.
3. **Prepara el vuelo** en **Planificación**. Elige un lanzador, una unidad de carga, una zona y un perfil. Para un vuelo orbital, ajusta altitud, inclinación, nodo y fase. El visor terrestre actualiza la zona de despegue y la órbita objetivo, no la trayectoria de ascenso. Con **Evaluar vuelo** puedes consultar el coste, el margen de rendimiento, el horario estimado y los encuentros previstos. Guarda la planificación o descarta el borrador.
4. **Autoriza y sigue el vuelo** en **Control de misión**. Desde allí puedes programar el despegue, lanzarlo al momento o cancelar el plan. La bitácora registra las etapas del vuelo y el resultado.

El reloj compartido admite **Pausa**, **1×**, **5×**, **10×**, **50×**, **100×**, **1000×**, **10 000×** y **100 000×**. Los dos últimos son para cruceros largos. Se conservan los hitos de vuelos, nóminas, caducidades y colisiones; los bots toman como máximo una decisión por agencia y sincronización. Los turnos adicionales que queden dentro del mismo salto se descartan, no se ponen en cola. Tras más de `CLOCK_IDLE_TIMEOUT` segundos reales sin sincronización (5 por defecto), se descarta el intervalo y el reloj vuelve a pausa. Selecciona de nuevo un ritmo para continuar.

## Cámara de lanzamiento

**Control de misión** muestra en 3D el vuelo propio más relevante; puedes elegir otro en el selector. La cámara **Automática** cambia con la fase, y **Torre**, **Seguimiento**, **A bordo** y **Orbital** fijan el ángulo. La vista necesita WebGL; sin él siguen disponibles la fase, el tiempo y la altitud.

- La escena refleja los hitos del vuelo: encendido, separación de etapas, inserción, descenso, aborto, rotura e impacto. No anticipa un fallo antes de que ocurra ni cambia su coste.
- Las patas se despliegan un minuto antes del contacto en un suborbital nominal o en el aterrizaje de una sonda. Un retorno fallido cae sin patas y se estrella.
- Lo que aterriza es la carga recuperada. El lanzador se consume al despegar y no hay propulsores reutilizables.
- La trayectoria, la altitud entre hitos y el momento de separación son ilustrativos. La duración y el resultado proceden de la simulación.
- Con aceleraciones altas, las fases cortas pueden pasar en un instante. Usa 1× a 10× para verlas completas.

## Planificaciones y zonas de lanzamiento

| Estado | Qué significa |
| --- | --- |
| **Pendiente** | El plan está guardado. No hay misión, gasto de lanzamiento ni reserva de zona. |
| **Programada** | Existe un vuelo y están reservados una unidad y el primer hueco desde la espera indicada, con un mínimo de un minuto. |
| **Lanzada** | El vuelo ha despegado, por horario o al usar **Lanzar** cuando la zona está libre. Su progreso se consulta en la tabla de vuelos de **Control de misión**. |
| **Cancelada** | Se canceló el plan pendiente o el vuelo antes del despegue. El motivo queda registrado. |

**Programar** y **Lanzar** comprueban que hay una unidad y una plaza de operaciones, que las misiones asignadas siguen disponibles y si hay riesgos de vuelo. Puedes editar o cancelar un plan pendiente y cancelar un vuelo programado, en ascenso, en inserción o en retorno suborbital: selecciona un motivo predefinido o explica **Otros**. Si el vuelo ya despegó, la planificación queda como **Lanzada** y la cancelación no repone la unidad.

Las zonas comparten su calendario entre el jugador y las agencias bot. Cancelar un vuelo programado antes de despegar libera su reserva; después de despegar se mantiene la cadencia.

| Zona | Intervalo simulado entre despegues |
| --- | ---: |
| Māhia · Launch Complex 1 | 3 h |
| Cabo Cañaveral | 4 h |
| Vandenberg | 5 h |
| Centro Espacial Guayanés | 6 h |

## Almacén y mercado abierto

Guardar un diseño no fabrica ni cobra nada. Cada unidad se compra al coste de sus piezas y conserva el diseño. Programar reserva el lanzador y la carga y cobra la tasa de lanzamiento (`LAUNCH_FEE`, 3 000 § para vuelos con inventario separado). Anular antes del despegue libera ambas unidades y devuelve la tasa, no el coste de fabricación. Despegar consume las dos unidades y la tasa no se devuelve, incluso si el vuelo falla. Archivar un diseño de lanzador no elimina unidades fabricadas ni cambia los vuelos programados. Los lanzadores históricos con carga integrada conservan sus reglas y no admiten una segunda carga.

Cualquier agencia puede ofrecer una unidad disponible por un precio fijo. El comprador ve el nombre, las prestaciones agregadas y el precio, no el despiece. La compra transfiere el importe al vendedor y la unidad al comprador; no transfiere el plano de fabricación. Si el precio o el vendedor han cambiado, hay que confirmar la oferta vigente. Una unidad anunciada no se puede reservar hasta retirar la oferta. Zenit puede publicar una unidad si ya ganó un contrato y conserva suficiente reserva de capital.

## Diseñador de carga útil

Combina una estructura, energía y comunicaciones; añade un instrumento o un módulo de maniobra o descenso si los necesitas. El diseñador muestra masa, diámetro plegado, altura y coste. La masa y la altura se suman; el diámetro es el mayor de los módulos. El inventario muestra cargas disponibles y reservadas. También puedes comprar unidades listas en **Mercado abierto → Cargas de catálogo**, sin adquirir el plano. Las cargas no se revenden entre agencias.

La cofia viene asociada a la primera etapa y fija el diámetro y la altura útiles. La masa admisible es el menor límite entre la cofia y la etapa superior; la masa también reduce el margen de vuelo. Los límites son parámetros de juego. El planificador no filtra ni corrige combinaciones incompatibles: un exceso de masa o de demanda provoca un fallo de ascenso; el exceso de tamaño se resuelve como fallo al desplegar la carga. Evaluar el vuelo muestra estos riesgos, pero no exige confirmarlos para autorizar el despegue. Las transferencias requieren un módulo de maniobra o descenso; las operaciones en superficie requieren el de descenso.

## Misiones

En **Misiones**, inscríbete en rondas de **Investigación**, **Telecomunicaciones** o **Militar**. La categoría militar contiene una prueba de enlace de emergencia, no mecánicas de armamento. En **Planificación**, asigna una o varias misiones inscritas sin un filtro de compatibilidad. Una carga con cámara y antena de retransmisión, en órbita terrestre de hasta 800 km, puede cumplir **Cartografía terrestre** y **Puesta en servicio de un enlace** con un solo vuelo. El enlace de emergencia requiere un retransmisor con respaldo y dos horas de operación. La investigación heliocéntrica, lunar y de espacio profundo requiere un instrumento científico.

Al finalizar, cada misión comprueba por separado perfil, destino, equipo, tiempo de operación y estado de su ronda, según corresponda. Cada ronda premia a un solo ganador; que un objetivo falle no invalida otros del mismo vuelo. Los resultados se consultan en **Control de misión**. **Acuerdos** queda para la diplomacia.

## Catálogo y visor orbital

El [catálogo](service/parts.py) reúne componentes de Rocket Lab, ESA y NASA. Los puntos y costes son de juego: el visor no está a escala y no certifica la compatibilidad de combinaciones reales. Las partidas anteriores conservan sus diseños retirados como referencia y sus vuelos programados o en curso no cambian. Para planificar nuevos vuelos, guarda un diseño con piezas actuales.

En **Planificación** y **Mapa del Sistema Solar**, elige **Sol** para ver las posiciones de los ocho planetas y cinco planetas enanos, o centra la vista en otro cuerpo para consultar sus satélites. El selector incluye 460 lunas de la tabla de [JPL](https://ssd.jpl.nasa.gov/sats/elem/); la mayoría son solo referencias y no son destinos de vuelo. Halley está disponible como destino idealizado, sin posición de referencia en el mapa. Arrastra para girar y usa **−/+** o **Ctrl + rueda** para acercar o alejar. Los círculos del color de la agencia son propios, los rombos dorados son rivales y los círculos grises huecos son de agencias inoperativas. Las sondas en superficie aparecen en la ficha de su cuerpo, sin coordenadas de aterrizaje.

La fecha del visor se muestra en UTC. El **01/01/2026 a las 00:00 UTC** es la época de referencia. Al fundar una partida nueva se guarda la hora UTC actual; una partida antigua sin fecha usa la época de referencia más el tiempo ya jugado. Las posiciones avanzan con el reloj de la partida y no con el tiempo transcurrido fuera del juego. El visor funciona sin servicios externos: usa [Astronomy Engine](https://github.com/cosinekitty/astronomy) para los planetas, Plutón, la Luna y las cuatro lunas galileanas; usa los [elementos osculantes de JPL SBDB](https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html) para los otros planetas enanos y los elementos medios de JPL para las demás lunas. Estos últimos son aproximaciones para visualización, no efemérides de navegación. La cartografía terrestre deriva de [Natural Earth 1:110m Land](https://github.com/nvkelso/natural-earth-vector/blob/v5.1.2/geojson/ne_110m_land.geojson).

En el **Registro orbital** puedes consultar objetos de todas las agencias y ordenar la retirada de los tuyos.

## Cartera de agencias, quiebra y mercado

En **Agencia → Cartera de agencias** puedes fundar otra o elegir **Dirigir** en cualquier agencia operativa de tu cartera. Solo una está al mando. Las demás conservan su propio capital, personal, diseños, contratos, misiones y objetos. Mientras no las diriges, sus misiones y gastos siguen avanzando con el reloj compartido, pero no toman decisiones automáticas. Sus objetos se muestran como ajenos y cada agencia compite y negocia por separado, incluso frente a otras del mismo propietario.

La primera fundación es gratuita. Para ampliar la cartera, la agencia al mando aporta 500 000 §: 250 000 § se consumen en la fundación y 250 000 § pasan a la nueva. La agencia que financia conserva su actividad y no cierra por el cambio de mando. La partida se guarda con la nueva agencia al mando y el reloj en pausa.

Una agencia quiebra cuando su capital baja de cero. El reloj avisa cuando quedan menos de 48 horas simuladas de autonomía. Al quebrar se cancelan sus misiones, contratos y alianzas, pero sus satélites siguen en órbita, sin operatividad y con riesgo de colisión. Si quiebra la agencia al mando, el reloj se pausa y pasas a otra agencia operativa de tu cartera. Si no queda ninguna, puedes volver a fundar con 250 000 § netos de financiación inicial, en la misma partida. Los bots no vuelven a fundar: cuando no queda ninguno operativo, **Control de misión** lo indica y la partida continúa sin nuevos rivales automáticos.

Los objetos de agencias inoperativas se compran en el **Registro orbital**. El precio parte del coste de lanzamiento y se reduce a la mitad por cada 90 días en órbita y por cada 168 horas de operación, de forma acumulada, hasta un mínimo del 10 %. La compra cambia el propietario, no la órbita ni el riesgo de impacto. El comprador puede retirarlo por 5 000 § (30 minutos simulados), pero no reanuda la misión ni cobra su contrato. El residuo externo no se vende. Los bots pueden adquirir un solo objeto a la vez y conservan al menos 150 000 § al comprar; su retirada rutinaria se limita a sus propios vehículos de misiones completadas y no limpia el catálogo externo ni los objetos adquiridos.

El capital inicial, la inversión y los parámetros de precio están en [`config`](config/__init__.py).

## Agencias rivales

Cada agencia tiene su propio presupuesto, personal, diseños y cartera de misiones. Hay tres rivales iniciales: **Aurora Orbital** (vuelos suborbitales, turno cada 2 h), **Meridiano Espacial** (observación orbital, cada 3 h) y **Zenit Espacial** (observación orbital, cada 4 h). Usan las mismas órdenes y reglas de planificación, autorización y reservas que la agencia del jugador; sus estrategias automáticas eligen qué acciones ejecutar. El primer turno de cada bot se cuenta desde el inicio de la partida o desde su incorporación a un guardado anterior. A 1000×, dos horas simuladas equivalen a unos siete segundos reales. En pausa no hay turnos nuevos.

Las agencias compiten por un único premio en cada ronda y comparten el espacio orbital. Se pueden enviar propuestas a los bots y responder a las suyas. Aurora acepta propuestas si el remitente dispone de al menos 40 000 §; Meridiano y Zenit también exigen que haya ganado algún contrato. Quien propone paga 10 000 § cuando se firma y ambos socios reciben un 10 % adicional en sus premios. Las partidas anteriores se convierten al formato multiagencia sin empezar de cero. La consola sigue siendo local, con un jugador humano; no implementa cuentas ni multijugador en red.

## Calculadoras y decisiones de los bots

- En **Planificación → Evaluar vuelo** ves el gasto operativo, el coste pendiente si aún no hay una unidad lista y el resultado con y sin premio. Si asignas varias misiones, el detalle económico de plazo y premio muestra la primera como referencia; la liquidación real es individual.
- En **Calculadora → Encuentro orbital** puedes escoger dos objetos que orbiten el mismo cuerpo y revisar de 1 a 168 horas. La consulta tiene en cuenta las retiradas programadas y no modifica la partida. **Transferencia entre órbitas terrestres** estima tiempo y Δv entre dos órbitas circulares coplanares.

Los bots comparan planes viables y la opción de esperar. Descartan encuentros previstos, insuficiencia de capital, vuelos fuera de plazo y planes que acabarían después o al mismo tiempo que el primer rival conocido. La puntuación pondera beneficio, margen de rendimiento, holgura y tiempo de espera del sitio. Aurora prioriza ciclos cortos, Meridiano protege su reserva y prefiere mayor margen, y Zenit da más peso a la holgura del plazo. Para el mismo estado, la decisión y el desempate son reproducibles.

Ejecuta el banco de pruebas sin instalar Ollama:

```sh
python -m tools.evaluate_bots --rounds 8 --seed 3
```

El evaluador mide el criterio económico frente a esperar y la latencia de selección, no el coste de propagar órbitas ni de escribir en SQLite. El criterio de referencia no tiene en cuenta las reservas específicas de cada perfil; una renuncia por prudencia puede aparecer como desacierto económico.

Si quieres comparar con un modelo como diagnóstico:

1. Descarga un GGUF y apunta a él la línea `FROM` del [Modelfile](Modelfile). El modelo recomendado es **Qwen3.5-4B** en Q4_K. Los pesos no se versionan.
2. Desde la raíz, ejecuta `ollama create space-mission-bot:latest -f Modelfile`.
3. Ejecuta el evaluador con `--model space-mission-bot:latest`. No hace falta configurar ni reiniciar la web.

Ollama debe estar disponible en `127.0.0.1` en el puerto `OLLAMA_PORT` (11434 por defecto). `OLLAMA_TIMEOUT` ajusta el tiempo de espera y `OLLAMA_OPTIONS`, los parámetros de inferencia. Solo el evaluador envía estos parámetros y el prompt de [`service/bot_decisions.py`](service/bot_decisions.py), que tienen prioridad sobre los del Modelfile.

Para medir un modelo con situaciones generadas por el motor, ejecuta:

```sh
python -m tools.evaluate_bots --model space-mission-bot:latest --rounds 8 --seed 3
```

Se considera acierto competir cuando ningún rival programado termina antes y esperar cuando alguno lo hace. Estas mediciones se hicieron antes de incorporar la tercera agencia bot, en un i7-13700, solo con CPU y temperatura 0,3:

| Modelo | Acierta al competir | Acierta al esperar | Latencia mediana |
| --- | --- | --- | --- |
| Qwen3.5-4B Q4_K | 64/64 | 25/32 | 3,3 s |
| Qwen2.5-1.5B Q8_0 (`--rounds 4`) | 32/32 | 1/16 | 1,6 s |

El 1.5B compite casi siempre, haya o no un rival por delante. El 4B distingue ambos casos y a veces se equivoca, sin que el prompt se lo pida. Subir `temperature` en `OLLAMA_OPTIONS` aumenta esos errores; bajarla los reduce.

El modelo recibe un resumen y elige un identificador. No calcula órbitas, no ejecuta órdenes y no se ejecuta en segundo plano durante la partida. La diplomacia y las retiradas rutinarias usan reglas independientes del selector de vuelos.

## Modelo de vuelo

- Los puntos de las etapas aportan capacidad; 25 kg de carga añaden un punto de demanda. Una órbita terrestre más alta o un plano más alejado de la inclinación de referencia aumentan la demanda. La evaluación muestra ambos valores y su diferencia. El motor no calcula el Δv disponible del cohete, el consumo de propelente ni la compatibilidad mecánica real.
- Un suborbital nominal dura **15 minutos simulados**, termina con recuperación y no deja objetos en órbita. Un intento orbital con margen insuficiente, sin etapa de inserción o con una órbita demasiado baja puede despegar, volver y terminar como fallido.
- Una inserción nominal tiene **10 minutos de ascenso** y **3 de inserción**. Las operaciones orbitales duran **1 a 168 horas** después de circularizar. El periodo se calcula con el radio y la gravedad terrestre: alrededor de **93 minutos a 420 km**. Una misión completada no retira automáticamente su satélite.
- Desde una órbita de aparcamiento terrestre de 250 km, los vuelos pueden transferirse a otra órbita terrestre, salir de la esfera de influencia hacia una órbita solar, o llegar a la Luna, Venus, Marte, Fobos, Europa, Ceres y Halley. Las sondas de superficie requieren un módulo de descenso. El tiempo de transferencia y el Δv se aproximan con medias elipses de transferencia entre radios de referencia, más ajustes para escape o descenso. El Δv aumenta la demanda de puntos; un Saturn V de juego puede lanzar una carga ligera a órbita baja, aunque sale más caro.
- El motor procesa salida, crucero, llegada y operaciones como hitos. Usa órbitas circulares de dos cuerpos para los objetos insertados y calcula colisiones **dentro del mismo marco orbital**. La evaluación cubre al menos **24 horas en órbita**; avisa a **5 km**, y un impacto a **100 m** pierde ambos objetos y pausa el reloj. No hay fragmentos ni colisiones en crucero.
- No se calculan ventanas de transferencia con efemérides, asistencias gravitatorias, trayectorias continuas de ascenso o crucero ni terreno de aterrizaje. Los viajes largos requieren financiación para nóminas; el premio no garantiza cubrirlas. Las efemérides del mapa no determinan la llegada de las naves.

## Pruebas y desarrollo con IA

Con el servidor parado o desde otra terminal, ejecuta estas comprobaciones desde la raíz. En Windows, usa `.\.venv\Scripts\python.exe` en lugar de `python` si no has activado el entorno virtual.

```sh
python -m pip check
python -m unittest discover -s tests -v
```

Las pruebas no necesitan servidores en ejecución. [GitHub Actions](.github/workflows/tests.yml) ejecuta las mismas comprobaciones en Windows y Linux. [AGENTS.md](AGENTS.md) explica la arquitectura, cómo modificar el catálogo y qué comprobar antes de entregar cambios. GitHub Copilot tiene su [propio punto de entrada](.github/copilot-instructions.md) a esa guía.

El [boceto de la ventana principal](bocetos/main_notes.md) documenta el diseño original. El servidor de comprobación de Flask es independiente; la consola guarda la partida directamente en SQLite.

## Créditos

- [Three.js 0.185.0](https://threejs.org/), incluido en el repositorio con su [licencia MIT](web_site/static/vendor/three/LICENSE)
- [Creación de la barra superior de ventanas del cliente](https://www.youtube.com/watch?v=s0cpxPSN4k4)
- [Logotipo](https://icon-icons.com/es/icono/lanzamiento-de-proyectiles-espacio-nave-inicio/106797)