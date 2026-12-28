# Resumen del Proyecto: Mad Trout Lab
**Canal educativo de pesca con mosca producido con código, IA generativa y motion design cinematográfico**

---

## 1. Visión y Propuesta de Valor
La pesca con mosca tiene una demanda educativa masiva en YouTube (tutoriales base con 500 K a 4,6 M de vistas), pero gran parte de su física es invisible para una cámara convencional en el río: la línea desaparece en el aire, el arrastre hidráulico (*drag*) no se percibe a simple vista, los nudos se tapan con los dedos y el comportamiento de la trucha ocurre bajo el agua.

**Mad Trout Lab** resuelve esa brecha combinando **tomas cinematográficas reales o fotorrealistas** con **capas técnicas de hidrología, telemetría y 3D científico**, narradas con ritmo contemplativo de documental de historia natural.

---

## 2. Identidad, Idioma y Estrategia de Monetización
- **Nombre elegido:** **Mad Trout Lab** (descartados *Trout Eye* por colisión SEO con *Z-Man Trout Eye Jigheads* y *Dead Drift* por saturación genérica).
- **Idioma principal:** **Inglés** (mercados EE. UU., Canadá, Australia, Reino Unido y Nueva Zelanda, donde el RPM en videos largos educativos oscila entre $5 y $12+ USD vs. ~$1 USD en LATAM, además de mejores presupuestos de patrocinios y afiliados).
- **Estrategia bilingüe en un solo canal:** Pista principal en inglés británico documental (`en-GB-RyanNeural`) + pista secundaria en español latinoamericano (`es-MX-JorgeNeural`) generada desde el mismo script para **YouTube Multi-language Audio**.
- **Modelo de ingresos:**
  1. **Shorts / Reels / TikTok (`9:16`):** Captación rápida de audiencia.
  2. **Videos largos de YouTube (`16:9`, 6–9 min):** Monetización fuerte vía AdSense *mid-roll*.
  3. **Ingresos desde el día 1:** Guías visuales descargables en PDF (usando los mismos fotogramas del proyecto), enlaces de afiliado y *placements* integrados de equipamiento (`ROD_PLACEMENT`).

---

## 3. Ecosistema Técnico Seleccionado (Repositorios de GitHub)
A partir de la auditoría de los 100 repositorios favoritos del proyecto y la guía de *Motion Design con Claude Opus 5.6*, el stack quedó organizado por función:

| Fase del flujo | Repositorios clave | Rol en el proyecto |
| :--- | :--- | :--- |
| **Referencia y *shot list*** | `JuneYaooo/rea-video` | Desarmar videos referentes plano a plano en formato `VIDEO.md`. |
| **Base visual fotorrealista** | `Comfy-Org/ComfyUI` + **Wan 2.1 (Diffusers GPU)** | Generación de planos de río, macro de moscas y tomas subacuáticas en Colab Pro (L4/A100). |
| **Motor 3D científico** | `EL4CTEO/blender-skills`, `ahujasid/mcp-for-blender` | Escenas imposibles de filmar en estudio oscuro (cono de Snell, columna de agua, nudos macro). |
| **Animación por código** | `seeconever/motion-studio`, `sarpstar/cinecode`, `doorlessai/explainer-video` | Referencia de arquitectura determinista (`clock.json` + `seek(t)` + `CLAUDE.md`). |
| **Audio y doblaje** | `jamiepine/voicebox`, `ACE-Music/ACE-Music-V1-Flash`, `FFmpeg/FFmpeg` | Evolución futura de voz orgánica, música acústica local y ensamblaje acelerado por GPU. |

---

## 4. Evolución Iterativa del Piloto #1 (*Dead Drift vs. Drag*)
Todo el desarrollo se validó directamente desde el teléfono usando **Google Colab Pro (NVIDIA L4)**:

1. **Iteración 1 — Canvas 2D (`piloto1_pesca_mosca_colab.ipynb`):** Validó el flujo completo `voice.py -> clock.json -> score.py -> render -> mux`, pero el resultado visual era caricaturesco y la voz estaba en español de España.
2. **Iteración 2 — Blender 4.5 Cycles GPU (`piloto1_v2` y `v2_audited`):** Se auditó y optimizó Cycles GPU (eliminando `VolumeAbsorption` en plano abierto, agregando persistencia en Drive, reanudación `--resume` y parche de denoiser `OPENIMAGEDENOISE`). Comprobó una lección clave: **el 3D procedural a pleno sol se ve como videojuego**, no como cine.
3. **Iteración 3 — Híbrida Cinematográfica v1 (`mad_trout_lab_ep01_hybrid_ai_cinema.ipynb`):** Generó un río patagónico fotorrealista con Wan 2.1 en GPU L4. El río alcanzó calidad cinematográfica real, pero evidenció dos fallas: el bug de subtítulos gigantes de `libass` y la artificialidad de dibujar un pez 2D sobre agua real.
4. **Iteración 4 — 3-Shot Cinema Hybrid v2 (`mad_trout_lab_ep01_hybrid_v2_cinema.ipynb`):** Arquitectura actual lista para producción:
   - **Plano 1:** Close-up macro de *Parachute Adams #14* + ficha técnica y *placement* de equipo.
   - **Plano 2:** Reutilización del río patagónico en caché + vectores hidráulicos confinados al cauce (*Thalweg*, *Shear Zone*, *Eddy*), pines vectoriales minimalistas, arco `CAST · 6.2 m` y caña realista de grafito con anillas y ligaduras doradas.
   - **Plano 3:** Corte a toma subacuática real con trucha marrón ascendiendo y transición de audio subacuático.
   - **Tipografía:** Subtítulos minimalistas en **Lato (31 px)** renderizados directo en Pillow.

---

## 5. Plan de Lanzamiento: Serie Inicial de 10 Episodios (Regla 1 Largo -> 3 Cortos)
Cada episodio largo en YouTube (`16:9`, 6–9 min) se diseña en módulos que generan automáticamente **3 cortos verticales (`9:16`, 20–40 s)** para TikTok, Instagram Reels y YouTube Shorts:

| # | Video largo en YouTube (`16:9`) | Enfoque visual / 3D | 3 Cortos derivados (`9:16`) |
| :---: | :--- | :--- | :--- |
| **1** | **Why Your Dry Fly Always Drags (And How to Fix It)** | 3-Shot Híbrido (Macro + Río Patagónico + Subacuático). | *Drag vs. Dead Drift* · *1-second upstream mend* · *Reach cast in 20s*. |
| **2** | **How to Read Any Trout River in 3D** | Río real + cortes hidráulicos de pozones y colchones. | *Why 90% of the river holds no trout* · *Boulder cushion* · *Riffle, Run, Pool*. |
| **3** | **The Physics of a Fly Cast: Tight Loops vs. Tailing Loops** | Física lateral 2.5D/3D (arco 10 a 2 y onda viajera). | *Why you get wind knots* · *The abrupt stop rule* · *Rod tip path*. |
| **4** | **Inside a Dry-Dropper Rig: What Happens Underwater** | Diorama 3D en estudio oscuro (columna de agua + tungsteno). | *How deep is your nymph?* · *Dry-dropper cheat sheet* · *Indicator lag*. |
| **5** | **How Trout Actually See Your Fly (The Trout's Window)** | Subacuático + cono de Snell (97,5°) en 3D. | *The Trout's Window* · *Tippet shadow* · *Dry fly footprint*. |
| **6** | **Match the Hatch: 3 Aquatic Insects Every Angler Must Know** | Columna de agua con ciclos de efémera, tricóptero y plecóptero. | *Nymph → Emerger → Dry* · *Why trout ignore dries* · *Mayfly vs. Caddis*. |
| **7** | **The Only 3 Fly Fishing Knots You Need (No Fingers)** | Macro 3D limpio sobre fondo oscuro. | *Improved Clinch* · *Triple Surgeon* · *Why bad knots slip*. |
| **8** | **Euro Nymphing Physics: Tension, Angles & Tungsten** | Comparativa de hundimiento por diámetro de tippet y tensión. | *Thinner tippet sinks 2x faster* · *Indicator vs. tight-line* · *45° sighter*. |
| **9** | **Fly Line Tapers Explained: Why Weight-Forward Casts Differently** | Perfiles 3D de masa (WF vs. DT vs. Sink-tip). | *The line casts the fly* · *WF vs. DT* · *Sink-tip angle*. |
| **10** | **How to Approach & Land a Trout Without Spooking the Pool** | Cono de visión, vibraciones de vadeo y devolución. | *Upstream approach* · *Side pressure* · *Keep 'em wet science*. |

---

## 6. Próximos Pasos Inmediatos
1. Ejecutar hasta la **Celda 4 (*Check*)** de `mad_trout_lab_ep01_hybrid_v2_cinema.ipynb` en Colab Pro (GPU L4) y validar los 5 fotogramas clave (macro, hidráulica, drag, mend y subacuático).
2. Ajustar coordenadas exactas de los pines sobre las rocas del río en caché si hiciera falta y compilar el MP4 HD final (Celda 5).
3. Reservar `@madtroutlab` en YouTube, Instagram y TikTok, y publicar los primeros 3–5 cortos de prueba antes de producir el primer episodio largo de 8 minutos.