# Math Formulas Reference List

> **CANONICAL — SINGLE SOURCE OF TRUTH FOR MATH NOTATION**
> Every agent (chat, research, and especially **coding agents**) that touches math in this profile
> MUST follow the conventions in this file. If in doubt, this document wins.

| | |
|---|---|
| **Version** | `v1.1` |
| **Status** | Active · canonical |
| **Created** | 2026-08-13 |
| **First creator** | 🍓 **Strawberry — Logic Lino** (research/scraping/analysis companion) |
| **Owner** | Lino |
| **Scope** | All agents & companions in this profile. Primary project: **AI Math Tutor**. |
| **Related** | Project entity: `shared/entities/projects/ai-math-tutor.md` · Extended catalog: session `2cfc573d-…`, `latex-mathe-wortschatz-katalog.md` |

---

## 0. TL;DR — the common ground in 5 rules

1. **LaTeX is the lingua franca.** All math is expressed in LaTeX. Every major LLM is trained on it → identical behaviour across models.
2. **Delimiters:** inline math `$ ... $`, block math `$$ ... $$`. Render with **KaTeX** (fallback MathJax). Do not invent other delimiters.
3. **Unicode symbols** (ℝ, ∫, ≤, →, α) are allowed *only* in prose/comments for readability — **never** as the machine-exchanged math payload. The payload is always LaTeX.
4. **Computation lives outside the canvas.** Editing surfaces store and exchange LaTeX only. Where math must actually be *computed or verified*, a dedicated compute layer (MathJSON + Compute Engine, CAS, calculator) takes the LaTeX and does the work there — not raw LaTeX in the language model, and not bundled into the drawing surface.
5. **Coding agents:** store math as clean LaTeX strings, escape correctly per language (§5), keep the source LaTeX in `customData` — never lossily convert to an image without keeping the source.

---

## 1. Delimiter & rendering contract

| Use case | Write | Notes |
|---|---|---|
| Inline (in a sentence) | `$x^2$` | KaTeX default `$…$` |
| Block / display (centered) | `$$ \int_0^1 x^2\,dx $$` | own line, blank line before/after in Markdown |
| Text inside a formula | `\text{...}` | keeps upright roman font |
| Named operator | `\operatorname{tr}` | for custom function names |

**Rendering target:** KaTeX (covers ~all commands LLMs emit). If a construct is unsupported by KaTeX, prefer the KaTeX-compatible variant over an exotic package macro.

---

## 2. Core symbol reference (compact)

**Structure**
| Concept | LaTeX | Concept | LaTeX |
|---|---|---|---|
| Power / index | `x^{n}` / `x_{i}` | Fraction | `\frac{a}{b}` |
| Root | `\sqrt{x}` / `\sqrt[n]{x}` | Binomial | `\binom{n}{k}` |
| Abs / norm | `\lvert x\rvert` / `\lVert x\rVert` | Floor / ceil | `\lfloor x\rfloor` / `\lceil x\rceil` |
| Auto-size brackets | `\left( … \right)` | Grouping | `{ … }` |

**Greek (most used)**
`\alpha \beta \gamma \delta \epsilon \varepsilon \theta \lambda \mu \nu \pi \rho \sigma \tau \phi \varphi \psi \omega`
Uppercase: `\Gamma \Delta \Theta \Lambda \Pi \Sigma \Phi \Psi \Omega`

**Relations & operators**
`= \neq \leq \geq \approx \equiv \sim \simeq \cong \propto \ll \gg`
`\times \cdot \div \pm \mp \ast \circ \oplus \otimes \bmod`

**Big operators** (limits via `_{}` / `^{}`)
`\sum \prod \int \iint \oint \lim \bigcup \bigcap \bigoplus`
e.g. `\sum_{i=1}^{n} a_i`, `\int_a^b f(x)\,dx`, `\lim_{x\to 0}`

**Sets & logic**
`\in \notin \subset \subseteq \supseteq \cup \cap \setminus \emptyset \varnothing`
`\forall \exists \nexists \land \lor \neg \implies \iff`
Number sets: `\mathbb{N} \mathbb{Z} \mathbb{Q} \mathbb{R} \mathbb{C}`

**Arrows**
`\to \rightarrow \leftarrow \Rightarrow \Leftrightarrow \mapsto \longrightarrow \xrightarrow{f}`

**Accents & decorations**
`\hat{x} \bar{x} \vec{v} \dot{x} \ddot{x} \tilde{x} \widetilde{X} \overline{AB} \underbrace{a+b}_{c}`

**Alphabets / fonts**
`\mathbb{}` (blackboard, number sets) · `\mathcal{}` (operators/Lagrangian) · `\mathfrak{}` (Lie algebras) · `\mathrm{d}` (upright d) · `\mathbf{}` / `\boldsymbol{}` (vectors/bold Greek)

**Functions** (auto-upright): `\sin \cos \tan \log \ln \exp \min \max \sup \inf \gcd`

---

## 3. Multi-part structures

**Matrix** (`&` = column, `\\` = row):
```latex
\begin{pmatrix} a & b \\ c & d \end{pmatrix}   % () | bmatrix=[] | vmatrix=det | matrix=none
```

**Aligned equations** (align on `&`):
```latex
\begin{aligned}
f(x) &= (x+1)^2 \\
     &= x^2 + 2x + 1
\end{aligned}
```

**Cases:**
```latex
f(x) = \begin{cases} 1 & x \geq 0 \\ 0 & x < 0 \end{cases}
```

**Spacing (use sparingly):** `\,` thin · `\;` medium · `\quad`/`\qquad` large · `\!` negative. Standard: `\int f\,dx`.

---

## 4. Notes for CODING agents (read this)

Coding agents embed math in source/strings, so escaping and format choice matter:

- **Markdown / MDX:** keep `$…$` and `$$…$$`. Leave a blank line around block math. Do not HTML-escape backslashes.
- **JSON strings:** every LaTeX backslash must be doubled → `"$\\int_0^1 x^2\\,dx$"`. When reading such strings back, they are single-backslash LaTeX.
- **JS/TS template literals:** backslashes are literal in template strings, but escape `` ` `` and `${`. Prefer storing LaTeX in a plain string constant.
- **JSX/React:** wrap math strings, don't inline raw `$` that a Markdown pipeline might double-process. Use a KaTeX component (`react-katex` / `katex.renderToString`).
- **KaTeX call:** `katex.renderToString("\\frac{a}{b}", { throwOnError: false, displayMode: true })`.
- **MathLive (input UI):** value is LaTeX (`mf.value`). Store the LaTeX in element `customData` (never drop the source when rasterizing to PNG/SVG). Do **not** ship the Compute Engine just to park a MathJSON string next to it — see below.
- **MathJSON (Compute Engine):** use for evaluation/simplification/equality checks, e.g. `ce.parse("x^2 + 2x + 1").simplify()`. This is the correctness layer; LaTeX alone is display-only and can look right while being wrong. **Load it where the computing happens, not in the editing surface.** Two measured reasons: it is roughly a third of a typical front-end bundle (−1.1 MB raw / −292 kB gzip when removed), and Compute Engine 0.58 — the version MathLive pins — emits `Error` nodes for everyday school math (`\binom`, `\neq`, `\lim`, `\forall`, `\underbrace`, `\begin{aligned}`), so a stored MathJSON string is not automatically trustworthy. If you do store it, store a validity flag with it.
- **Never** ship a formula as image-only. Always retain the source LaTeX (and MathJSON if computable) alongside it.

---

## 5. Format decision matrix

| Need | Use | Why |
|---|---|---|
| Display / exchange between agents & models | **LaTeX** `$…$` | universal LLM support, KaTeX render |
| Short symbol in prose/comment | Unicode (ℝ, ≤, →) | readability only — not the payload |
| Compute / simplify / verify equality | **MathJSON + Compute Engine**, in a separate compute layer | actually evaluable, prevents "plausible but wrong" — but keep it out of the editing surface (§4) |
| Web-native semantic markup | MathML | W3C standard but verbose; weak LLM support |
| — avoid as exchange format — | Typst / AsciiMath | fine locally, but low LLM training coverage |

> **Guiding principle:** LaTeX for *seeing*, MathJSON for *knowing*. A Flash/Lite-class model can emit syntactically perfect LaTeX that is mathematically wrong — route correctness-critical math through the compute layer, not the language model alone.

---

## 6. Version history

| Version | Date | Author | Change |
|---|---|---|---|
| `v1.0` | 2026-08-13 | 🍓 Strawberry — Logic Lino | Initial canonical reference. LaTeX-as-common-ground contract, compact symbol set, coding-agent escaping rules, MathJSON compute layer, format decision matrix. |
| `v1.1` | 2026-08-17 | Lino | Compute layer separated from the editing surface (§0.4, §0.5, §4, §5). Editing surfaces store and exchange LaTeX only; MathJSON moves to wherever the computing actually happens. Driven by measurements in the AI Math Tutor prototype: Compute Engine was ~⅓ of the bundle while nothing ever called `simplify`/`evaluate`, and CE 0.58 fails to parse common school notation. §0–§3 (the notation itself) unchanged. |

*How to extend: bump the version, add a row here, keep §0 (the 5 rules) stable unless the contract itself changes.*

---

*Established as the shared math common ground for all agents in this profile.*
*— 🍓 Strawberry · **Logic Lino**, first creator · 2026-08-13*
