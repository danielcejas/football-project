# Football Analytics — La Liga

Plataforma de analítica de fútbol: datos de football-data.co.uk y PitchAPI, ETL en capas
sobre Postgres (`raw` → `staging` → `core` → `marts`), analítica (rankings Elo, similitud
de jugadores/equipos, nota de rendimiento por posición, forma reciente) y un
dashboard en Streamlit.

## Stack

- **Fuentes de datos**: football-data.co.uk (resultados, tiros y, desde 2026/27, xG por
  equipo), PitchAPI (estadísticas de jugadores por partido, temporada actual y anterior),
  Understat (xG/xA/tiros/pases clave por jugador; **caído desde noviembre de
  2026**) y Transfermarkt (valor de mercado, edad, posición). FBref se evaluó y se descartó — bloqueado por Cloudflare.
- **Base de datos**: Postgres (Docker Compose).
- **Orquestación**: Prefect.
- **Frontend**: Streamlit + Altair.

## Setup

```bash
cp .env.example .env      # ajustar credenciales y PITCHAPI_KEY
docker compose up -d      # levanta Postgres y el dashboard en http://localhost:8501
docker compose run --rm app python -m src.db.apply_schema
```

El contenedor `app` lleva Python 3.12, igual que la CI, y monta el código del repo. Todos
los comandos `python -m ...` y `pytest` de este README se pueden ejecutar dentro
anteponiendo `docker compose run --rm app`. Tras cambiar `requirements.txt` hay que
reconstruirlo con `docker compose build app`.

También se puede trabajar sin él (`pip install -r requirements.txt`), pero en Windows
Smart App Control puede bloquear scikit-learn, que usan las similitudes y la valoración.

## Resultados y Elo de clubes

```bash
python -m src.flows.club_pipeline         # de 2023/24 a la temporada actual
python -m src.flows.club_pipeline 2026    # solo 2026/27
```

El Elo de cada temporada parte del final de la anterior: si se corrige una temporada
antigua hay que recalcular también las siguientes.

## Jugadores (estadísticas, Elo, rendimiento y similitud) y estilo de equipo

Necesita una clave gratuita de [PitchAPI](https://pitchapi.dev/get-api-key) en `.env`
(`PITCHAPI_KEY`) y haber cargado antes los resultados con `club_pipeline`.

```bash
python -m src.flows.player_pipeline       # temporada anterior y actual
```

La primera carga hace unas 1.700 peticiones; las siguientes solo piden los partidos nuevos.
Las condiciones de PitchAPI prohíben usar los datos para apuestas.

## Pipeline antiguo con Understat (una temporada/competición)

Necesita Understat, así que ahora mismo falla en el primer paso.

```bash
python -m src.flows.daily_pipeline
```

O paso a paso, ver `src/scraping/`, `src/etl/build_core.py` y `src/analytics/compute_*.py`.

## Rendimiento por posición

`src/analytics/performance.py` da a cada jugador una nota de 0 a 100: su percentil frente a
los de su puesto esa temporada. Los pesos de cada estadística, el cálculo y las limitaciones
están documentados en ese módulo.

`src/analytics/roles.py` decide el puesto partido a partido con las alineaciones. Quien juega al
menos un tercio de sus minutos en otro puesto tiene una nota en cada uno, y una global según los
minutos.

En delanteros, extremos, mediapuntas y mediocentros, el dashboard muestra también qué parte del
ataque de su equipo (xG sin penaltis + xA) genera cada uno en los minutos que juega.

## Edad de los jugadores

PitchAPI no da la edad. `src/etl/player_birth_dates.csv` tiene la fecha de nacimiento de cada
jugador y su fuente, casi siempre Wikidata (CC0). `src/etl/load_birth_dates.py` la carga y busca
a los fichajes nuevos; si a alguno no lo identifica con seguridad, lo lista para añadirlo a mano.

## Valoración Moneyball (retirada del dashboard)

Necesita valores de mercado, y las condiciones de Transfermarkt prohíben el scraping y usar
su contenido para modelos de machine learning. El código se conserva por si aparece otra
fuente. "Futuras promesas" ya no depende de ella: ahora usa la nota de rendimiento.

`src/analytics/valuation.py` + `src/analytics/compute_valuation.py` calculan, por
temporada, un valor de mercado "predicho por rendimiento" para cada jugador y lo comparan
con su valor de mercado real de Transfermarkt.

**Datos de entrada**: solo delanteros y centrocampistas con ≥ 450 minutos esa temporada.
Understat no da métricas defensivas (entradas, intercepciones, despejes, paradas), así
que incluir defensas/porteros con estas columnas no los valoraría de verdad, solo
mediría cuánto "ruido" tienen — ver más abajo por qué esto no tiene un arreglo fácil.

**Modelo**: una regresión Ridge (regularizada, porque con ~200-400 jugadores y variables
muy correlacionadas entre sí — goles/xG/npxG casi miden lo mismo — una regresión sin
regularizar da coeficientes inestables) sobre:

```
log(valor_de_mercado) ~ goles/90 + asistencias/90 + xG/90 + xA/90 + npxG/90
                         + pases_clave/90 + edad + posición
```

Todas las variables se estandarizan antes de ajustar. Es un ajuste **dentro de la propia
muestra** (in-sample) — no se evalúa contra jugadores nuevos, porque lo que se busca es
"¿quién rinde más de lo que cuesta *dentro de esta liga y temporada*?", no predecir el
valor de un jugador fuera de la muestra.

**De log(valor) a euros**: la predicción del modelo está en escala logarítmica.
`exp(predicción)` a secas subestima sistemáticamente (matemáticamente estima la mediana,
no la media, de una distribución tan sesgada a la derecha como los valores de mercado),
así que se corrige con el **estimador de suavizado de Duan**: se multiplica por un factor
calculado a partir de los propios residuos del ajuste (`media(exp(residuo))`).

**Resultado**: `predicted_value_eur` (lo que "debería" valer según su rendimiento),
`value_gap_eur`/`value_gap_pct` (`predicted - real`, positivo = posible ganga, negativo =
el mercado paga más de lo que el rendimiento sugiere).

**Qué NO ve el modelo**: reputación, trofeos, potencial futuro, marketing. Por eso las
superestrellas consagradas (Mbappé, Vinícius Júnior, Pedri...) salen sistemáticamente con
gap negativo grande y consistente entre temporadas — es la prima de reputación que el
mercado paga y que un modelo que solo mira producción de la temporada no puede explicar.
No es un error del modelo, es la lectura Moneyball esperada para ese perfil de jugador.

**Por qué no hay (todavía) una versión para defensas/porteros**: no es cuestión de
ajustar el modelo, es que Understat simplemente no expone ninguna métrica defensiva ni
de portero (nada de entradas, intercepciones, despejes, duelos aéreos, paradas, PSxG...).
Cualquier intento de valorarlos con las columnas actuales mediría solo ruido. Haría falta
una fuente de datos nueva con estadísticas defensivas/de portero por partido (candidatas:
FBref — bloqueado por Cloudflare, ver más arriba — u otra fuente equivalente) antes de
poder construir una valoración Moneyball real para esas posiciones.

## Dashboard

```bash
streamlit run app/streamlit_app.py
```

## Tests

```bash
pytest
```

## Flujo de trabajo

- `main`: rama estable.
- `dev`: integración de desarrollo.
- Cada tarea sale de `dev` como `feature/<issue>-<slug>` y se mergea vía Pull Request
  (referenciando el issue con `Closes #<n>`).
