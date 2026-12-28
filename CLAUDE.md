# CLAUDE.md — Mad Trout Lab (Estándar de Producción Cinematográfica por Código)

Este archivo define las reglas permanentes de arquitectura, estética, rigor hidrológico y lecciones aprendidas para todos los episodios y cortos de **Mad Trout Lab**. Todo agente de código (Claude Code, Codex, Gemini CLI) debe respetar estas directrices antes de modificar o generar escenas.

---

## 1. Identidad de Marca y Estrategia de Idioma
- **Canal:** `Mad Trout Lab` (`@madtroutlab`).
- **Tono narrativo:** Documental de historia natural (cadencia pausada, contemplativa y científica tipo *BBC Earth* / *Patagonia Films*).
- **Idioma principal (Master):** Inglés británico documental (`en-GB-RyanNeural`, `rate="-9%"`, `pitch="-4Hz"`), orientado a mercados de alto RPM y patrocinios (EE. UU., Canadá, Reino Unido, Australia, Nueva Zelanda).
- **Idioma secundario:** Español latinoamericano (`es-MX-JorgeNeural` o `es-CL-LorenzoNeural`), exportado automáticamente como pista `.m4a` adicional para **YouTube Multi-language Audio** y subtítulos `.srt` bilingües.
- **Firma visual (`MAD TROUT LAB`):** Tipografía minimalista con amplio espaciado (`M A D   T R O U T   L A B`), filetes finos en dorado arena (`#E8CE8C`) y opacidad contenida (~62–82 %).
  - En `9:16`: centrada arriba en zona segura (`y = 5.6%`).
  - En `16:9`: esquina superior izquierda (`x = 56px, y = 42px`).

---

## 2. Arquitectura Determinista (Voz Primero -> 3 Planos -> Capa Óptica -> Mux)
1. **Audio primero (`voice.py` -> `clock.json`):** Nunca estimar tiempos a mano. `voice.py` sintetiza cada bloque narrativo, mide su duración exacta con `ffprobe` y genera `clock.json`, `build/subtitles_en.srt` y `build/subtitles_es.srt`.
2. **Diseño sonoro procedimental (`score.py`):** Genera ambiente estéreo de río de montaña, cama armónica cálida tipo chelo en Re, transición de filtro paso bajo al entrar en planos subacuáticos y efectos físicos sincronizados a `clock.json`.
3. **Estructura cinematográfica en 3 planos (`prepare_shots.py`):**
   - **Shot 1 (Close-up Macro):** Detalle real/fotorrealista de la mosca atada al tippet antes del lance + ficha técnica (`FLY_SPEC_TITLE`, `FLY_SPEC_DETAIL`) y línea de equipamiento (`ROD_PLACEMENT`).
   - **Shot 2 (Plano Aéreo / Río Real o IA GPU):** Base fotorrealista (Wan 2.1 GPU o clip real 4K) con etalonaje documental, grano 35 mm y loop continuo mediante `xfade`.
   - **Shot 3 (Subacuático Real — "Dentro del río"):** Toma inmersiva bajo el agua mostrando el comportamiento real de la trucha (nunca usar siluetas 2D caricaturescas para el pez).
4. **Caché persistente:** Todos los planos base generados o subidos se cachean en Google Drive (`build/shots/` o `build/bg_ai_raw_{ASPECT}.mp4`). Si se ajustan textos, pines, voz o trayectorias, **no** se regenera el video base.
5. **Bucle `Check -> Full`:** Ejecutar siempre `--mode check` (5 fotogramas clave) antes de renderizar la secuencia completa (`--mode full`).

---

## 3. Reglas Visuales, Hidrología y Placements
- **Subtítulos renderizados en Pillow (NUNCA `libass` crudo):** Usar fuente **Lato** o **Roboto** a `31 px` (en `1080×1920`) o `28 px` (en `1920×1080`), máximo 3 líneas, centrados en zona segura inferior (`y ~ 85.5%` en `9:16`) con respaldo translúcido suave. Para YouTube `16:9` master, usar `BURN_SUBS="none"` y subir `.srt` aparte.
- **Rigor hidrológico y técnico:**
  - Integrar vocabulario real de hidráulica fluvial: *Thalweg*, *Shear Zone* (`Δv`), *Velocity Shelter*, *Eddy*, *Hydraulic Drag*, *Dead Drift*, *Holding Lie*.
  - Confinar los vectores de flujo estrictamente al cauce del río (nunca sobre vegetación o bordes). La longitud de las flechas debe ser proporcional a la velocidad local (`1.8 m/s` vs. `0.4 m/s`).
  - Usar **pines vectoriales minimalistas** (gota invertida + línea guía) para hitos en el río (ej. `BOULDER · Velocity Shelter`, `HOLDING LIE · 0.4 m/s`).
  - Mostrar telemetría puntual en momentos clave (ej. arco `CAST · 6.2 m · illustrative`). Toda cartela o pin con velocidades (`m/s`), `Δv` o la distancia de lance debe rotularse `illustrative`: son valores ilustrativos, no mediciones.
- **Equipamiento y futuros auspicios (*Placements*):**
  - La caña debe renderizarse como un blank conificado realista de grafito oscuro con brillo especular, anillas metálicas y ligaduras con filete dorado (nunca una línea gris plana).
  - Mantener parametrizable `ROD_PLACEMENT` (ej. `"9'0\" 5-WT · WF5F"`) para adaptar menciones a patrocinadores o marcas sin rehacer el código.

---

## 4. Reglas de Ejecución en Google Colab Pro (Móvil / L4 / A100)
- **Persistencia obligatoria:** Montar Google Drive (`MyDrive/MadTroutLab/...`) para no perder progreso si se desconecta la pestaña móvil.
- **Preview móvil ligero:** El MP4 HD final se guarda en Drive; el reproductor embebido en Colab debe usar siempre un proxy liviano (`480p`, `< 2 MB`) para evitar que base64 colapse el navegador del teléfono.
- **Cuándo usar Blender Cycles 3D:** Reservar Blender 3D exclusivamente para **dioramas científicos en estudio oscuro** imposibles de filmar (ej. cono de visión de Snell, columna de agua *Dry-Dropper*, anatomía de nudos macro). Para ríos reales a luz de día, usar siempre la arquitectura **Híbrida Cinematográfica**.

---

## 5. Registro de Errores Corregidos (No Repetir)
1. **Canvas 2D plano:** Produce estética caricaturesca incompatible con un canal documental serio. Descartado para escenas de río.
2. **Blender 3D procedural a pleno sol:** Sin vegetación ni sombras complejas se ve como videojuego antiguo; además `VolumeAbsorption` sobre planos abiertos multiplica 4× el tiempo de render.
3. **OptiX Denoiser en Colab:** Falla en el contenedor Linux de Colab (`Failed to create OptiX denoiser`). Si se usa Cycles en Colab, usar `OPENIMAGEDENOISE` en CPU con `prefilter="FAST"` y `use_persistent_data=True`.
4. **Subtítulos quemados vía `ffmpeg subtitles=` (`libass`):** Sin declarar `PlayResX/PlayResY`, `libass` escala la fuente sobre `288p` generando texto gigante tipo cómic en medio de la pantalla. Solucionado renderizando subtítulos directo en Pillow con fuente Lato.
5. **Silueta 2D de pez sobre video real:** Rompe el fotorrealismo. Solucionado cortando a un Shot 3 subacuático real/fotorrealista.