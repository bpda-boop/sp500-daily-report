# Reporte diario del S&P 500 por sector

Cada día hábil, después del cierre del mercado, GitHub Actions descarga los precios del S&P 500 y publica un reporte con los 10 que más subieron y los 10 que más bajaron por sector, en 1 día, 1 semana, 1 mes y 1 año.

- **Último reporte:** `https://<tu-usuario>.github.io/<este-repo>/`
- **Archivo de días anteriores:** `https://<tu-usuario>.github.io/<este-repo>/archive.html`

Material educativo, no es recomendación de inversión. Datos: Wikipedia (lista del S&P 500) y Yahoo Finance (precios).

## Cómo funciona

| Archivo | Qué hace |
|---|---|
| `sector_movers.py` | Descarga la lista y los precios, y calcula los retornos por período |
| `sector_movers_template.html` | Diseño de la página |
| `build_site.py` | Arma la carpeta `docs/`: el último reporte, una copia por día, el archivo y los gráficos |
| `.github/workflows/daily.yml` | La tarea programada: tres intentos después de cada cierre (21:37, 03:17 y 08:43 UTC) |

## Configuración inicial (una sola vez)

1. **Settings → Pages → Build and deployment:** Source = *Deploy from a branch*, Branch = `main`, carpeta `/docs`. Save.
2. **Actions:** si aparece un aviso, pulsa *I understand my workflows, go ahead and enable them*.
3. **Prueba manual:** Actions → *Daily S&P 500 sector report* → **Run workflow**. Tarda unos 3 minutos. La página se actualiza 1–2 minutos después.

## Notas

- **Horario:** GitHub solo acepta horas en UTC y puede retrasar las tareas programadas; en diciembre de 2026 empezaban entre 4 y 6 horas tarde. Por eso hay tres intentos: el reporte debería estar listo antes de la siguiente apertura.
- **Días faltantes:** cada corrida revisa los últimos 10 días de mercado y publica los que no tengan reporte. Un día en curso o con datos incompletos se deja para el siguiente intento.
- **Feriados:** si el mercado no abrió, el reporte del último día hábil queda igual y no se crea nada nuevo.
- **60 días sin actividad:** GitHub desactiva las tareas programadas de un repositorio sin actividad. Los commits diarios del propio reporte deberían contar como actividad. Si te llega un correo de GitHub avisando que se desactivó, entra a Actions y vuelve a activarla.
- **Ejecutarlo en tu PC:** `py build_site.py` (requiere `pip install -r requirements.txt`).
