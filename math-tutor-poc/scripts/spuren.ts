/**
 * Die Spurenliste — an **einer** Stelle, und mit Nachweis, dass sie noch stimmt.
 *
 * Zwei Prueferinnen suchen dieselben verbotenen Namen: `tests/solution-free.test.ts`
 * im Importgraphen und `scripts/verify-solution-free.mjs` im **gebauten** `dist`.
 * Bis Auftrag 32c trug jede ihre eigene Kopie der Liste. Sie sind hier
 * zusammengelegt, weil zwei Kopien zwei Staende werden koennen — und weil genau
 * das passiert ist.
 *
 * ## Der Befund, aus dem diese Datei entstanden ist (Client-Review 32b, B-1)
 *
 * Beide Kopien suchten `solution_markdown`. Der reale Feldname ist seit dem
 * Redesign vom 2026-09-03 `solution_md`. Der Review baute Loesungsinhalt unter
 * dem heute gueltigen Namen ins Bundle: „keine Fundstelle", Ausgang 0, Suite
 * gruen. **Ein Waechter, der nicht mehr fehlschlagen kann** — nicht, weil nichts
 * leckte, sondern weil sein Gegenstand umgezogen war und er das nicht merkte.
 *
 * Die Namen nachzutragen loest den einen Fall. Der naechste Umbenennung faellt
 * genauso, und wieder faellt es niemandem auf: **Ein Waechter, der nichts
 * findet, sieht gruen aus.** Deshalb steht hier neben der Liste die Pruefung
 * ihrer selbst:
 *
 * > Ein Suchbegriff, der nirgends im System vorkommt, ist entweder veraltet oder
 * > falsch — und das muss auffallen.
 *
 * ## Die Erkennungsregel
 *
 * Jeder Eintrag traegt seine **Art**, und jede Art ist in beide Richtungen
 * pruefbar:
 *
 * | Art | Zusicherung | Rot, wenn |
 * |---|---|---|
 * | `aktuell` | der Begriff steht **heute** im Vertrag des Hosts | er dort verschwunden ist — dann ist er ein **Geist** |
 * | `historisch` | der Begriff stand dort einmal und darf nicht zurueckkommen | er dort **wieder** steht — dann ist er nicht historisch, sondern aktuell und falsch eingeordnet |
 * | `schreibweise` | die camelCase-Fassung eines gelisteten snake_case-Begriffs | sie sich nicht aus ihm ableiten laesst |
 *
 * `schreibweise` braucht **keinen** eigenen Beleg im Vertrag, und das ist keine
 * Nachsicht, sondern die Regel des Hosts selbst: `app/contracts/common.py` legt
 * `alias_generator=to_camel` fest — auf der Leitung heisst `solution_md` genau
 * deshalb `solutionMd`. Der Vertrag nennt die camelCase-Fassung nirgends, weil
 * er sie **erzeugt**. Sie faellt darum mit ihrem Grundbegriff: Verschwindet
 * `solution_md`, wird dieser Eintrag zum Geist, und `solutionMd` verliert seine
 * Ableitung. Dass der Host wirklich so uebersetzt, wird mitgeprueft — sonst
 * waere die Ableitung eine Annahme.
 *
 * ## Warum der Beleg aus dem **Host** kommt und nicht aus dem Client
 *
 * Der Auftrag laesst „Vertraege des Hosts oder des Clients" zu. Fuer **diese**
 * Liste bleibt nur der Host, und zwar zwingend: Es ist eine Liste **verbotener**
 * Namen. Ein Vorkommen im Client waere kein Beleg, sondern der Fund, den die
 * Pruefung meldet. Ein Begriff, den nur der Client kennte, waere ein Leck; ein
 * Begriff, den niemand kennt, ist ein Geist.
 *
 * ## Was der Vertrag ist — und was ausdruecklich nicht
 *
 * Gelesen werden die Module, die die **HTTP-Grenze** definieren: die zwei Router
 * (Pfade) und die drei Vertragsmodule samt gemeinsamer Basis (Feldnamen).
 * Kommentare und Docstrings werden vorher entfernt.
 *
 * Das ist die scharfe Stelle der Regel, deshalb ausgeschrieben: Wuerde der
 * ganze Hostbaum mitsamt Prosa gelesen, bestuende die Pruefung **immer**. Der
 * Host erklaert ausfuehrlich, was er *nicht* mehr hat — `/api/oracle/solution`
 * steht dort zweimal in Kommentaren, und `solution_markdown` steckt als
 * Teilzeichenkette in `reference_solution_markdown`, einem Beschriftungsblock
 * fuer den Prompt in `app/oracle/user_content.py`. Beides ist **kein**
 * Vertragsname; beides haette den Geist von gestern am Leben gehalten und den
 * Befund B-1 erneut verdeckt. Ein Prompt-Block ueberquert keine HTTP-Grenze.
 *
 * ## Die zweite Richtung: deckt die Liste noch, was es gibt?
 *
 * Ein Geist faellt auf. Ein **fehlender** Begriff nicht — genau das war B-1.
 * Deshalb wird auch umgekehrt geprueft, an der einen Stelle, an der es
 * mechanisch geht: Was der Agent-Realm anbietet, muss die Liste treffen.
 *
 *   * jede Route, die `app/oracle/router_agent.py` deklariert;
 *   * jedes Feld der Agent-Antwortvertraege, dessen **Name** den Loesungsstamm
 *     traegt (`solution`/`loesung`).
 *
 * Diese zweite Richtung hat bei ihrem ersten Lauf sofort etwas gefunden:
 * `solution_update` — die **neue** Musterloesung aus Modul C (damals
 * `app/oracle/rueckfrage/contracts.py`, auf der Leitung `solutionUpdate`) —
 * stand in keiner der beiden Kopien. Dieselbe Fehlerklasse wie B-1, ein zweites
 * Mal, unbemerkt. Since the cut of modules B and C the name stands below as
 * `historisch`: it must not come back.
 *
 * ## The client realm's responses, too — since order 37a (E-1)
 *
 * Until 37a the second direction read only the agent realm's contracts. A
 * field with the solution stem in a **client**-realm response — REVIEW-37 P7c
 * put `solution_hint` into the exercise list — was reported by nobody here, and
 * `verify:solution-free` ended with exit 0. In the client realm such a field is
 * not "not covered": it must not exist at all (invariant S). So it is reported
 * as FORBIDDEN, and the script goes red before it builds anything.
 *
 * **And the set of contract modules is no longer trusted.** Which files hold
 * the response models is read from the host's own tables — `ANTWORTMODELLE` in
 * both routers — and every model must be defined in a module this file reads,
 * on the side of its realm. A response model in a file nobody listed is
 * reported as UNREAD. Extending `VERTRAGSMODULE` by hand when that happens is
 * allowed; not noticing it is what this bound prevents
 * (`37a-auflagen-aus-dem-review-37.md` §3: extending a filter never fixes a
 * filter finding — a bound does).
 *
 * ## And their field sets, one by one — since order 43a
 *
 * Order 43 added `GET /api/instance` and a third client response, `InstanceView`.
 * The equality on the model **names** caught it and forced a decision — that is
 * what it is for. Measuring what else it caught showed the gap beside it: a
 * **third field** on that model was invisible. `clientFeldnamen` is a flat
 * union, so a new field simply joined it, and the only rule over that union is
 * the solution stem. A field named `region` changed nothing anywhere in this
 * tree — measured, not assumed (`ABSCHLUSSBERICHT-43a-instanzmodell.md` §4).
 *
 * So the same bound is drawn one level down: `clientResponseFields` maps each
 * client response model to the fields it declares, and
 * `tests/solution-free.test.ts` holds that map as an equality. A new field on a
 * response the browser receives is then a decision somebody makes, not a diff
 * nobody sees. This does not close gap 2 below — a solution under a neutral name
 * is still not recognised **as** a solution — but it stops it from arriving
 * unseen. The agent realm deliberately has no such map; the reason is at
 * `responseFields()`.
 *
 * ## Bekannte Luecken, ausdruecklich
 *
 * 1. **Umetikettieren bleibt moeglich.** Wird ein `aktuell`-Begriff zum Geist,
 *    kann jemand ihn auf `historisch` setzen statt den neuen Namen
 *    nachzutragen — die Pruefung waere wieder gruen. Dagegen steht nur eine
 *    Obergrenze (`MAX_HISTORISCH`) und die Pflicht zu einem Grund, der einen
 *    Auftrag oder ein Redesign nennt. Dieselbe Bauform, aus demselben Grund, wie
 *    `AGENT_REALM_AUSNAHMEN` im Host: eine Ausnahmeliste, die waechst, ist die
 *    naechste Verkleidung desselben Fehlers.
 * 2. **Der Stamm ist eine Wortregel.** Hiesse das Feld eines Tages
 *    `reference_body`, traefe die zweite Richtung es nicht. Sie faengt
 *    Umbenennungen innerhalb des Wortfelds, keine Umdeutungen.
 * 3. **Die Pruefung liest einen fremden Baum.** Fehlt
 *    `tutor-intelligence-host/`, wird sie **rot** und nicht uebersprungen: Eine
 *    Vertragspruefung ohne Vertrag ist eine Zusicherung ueber der leeren Menge.
 *    Gelesen wird ausschliesslich; geschrieben wird dort nichts.
 * 4. **Nested models from another file.** The bound follows the models named in
 *    `ANTWORTMODELLE`, not the models their fields refer to. A response model
 *    whose field type lived in a module outside `VERTRAGSMODULE` would bring its
 *    fields past this reader. Today every nested model sits in the file of its
 *    response; the host holds the complete field sets of every client response
 *    itself (`tests/oracle/test_invariante_s_routen.py`), and since order 43a
 *    the client holds the **declared** fields of each client response too
 *    (`clientResponseFields`) — the declared ones, so a change inside
 *    `TeilaufgabeAnsicht` or `AufgabenEintrag` still shows up only as the
 *    unchanged name of the nesting field. `tests/oracle-reentry.test.ts` holds
 *    `AufgabenEintrag` separately, for that reason.
 */
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

const hier = dirname(fileURLToPath(import.meta.url));

/** Der Clientbaum. */
export const CLIENT_WURZEL = join(hier, "..");

/** Der Hostbaum — nur lesend. Er liegt neben dem Clientbaum. */
export const HOST_WURZEL = join(CLIENT_WURZEL, "..", "tutor-intelligence-host");

/** Die Router: dort stehen die Pfade. */
const ROUTERMODULE = ["app/oracle/router_agent.py", "app/oracle/router_client.py"];

/** Der Agent-Realm allein — fuer die zweite Richtung. */
const AGENT_ROUTER = "app/oracle/router_agent.py";

/** Die Vertragsmodule: dort stehen die Feldnamen. */
const VERTRAGSMODULE = [
  "app/contracts/common.py",
  "app/oracle/aufgabe/contracts.py",
  // The answer of `GET /get-solution/{subexerciseId}` and its read path. It
  // stood in `app/oracle/solver/contracts.py` until the read contract left
  // module B; that file went with module B.
  "app/oracle/read_solution.py",
  // Since order W1-02: the oracle sub-agent's way back (`POST /save-solution`,
  // `GET /symbol-classes`) — request, answers and the write path in one file.
  "app/oracle/save_solution.py",
];

/** Die Antwortvertraege des Agent-Realms — fuer die zweite Richtung. */
const AGENT_VERTRAGSMODULE = [
  "app/oracle/read_solution.py",
  "app/oracle/save_solution.py",
];

/**
 * The client realm's contract modules — derived, not listed a second time.
 *
 * Every contract module that is not the agent realm's. Today
 * `app/contracts/common.py` and `app/oracle/aufgabe/contracts.py`.
 */
const CLIENT_VERTRAGSMODULE = VERTRAGSMODULE.filter(
  (modul) => !AGENT_VERTRAGSMODULE.includes(modul),
);

/** Wo die camelCase-Uebersetzung des Hosts festgelegt ist. */
const ALIASMODUL = "app/contracts/common.py";

/** Where the host's modules live — searched for the definitions of response models. */
const HOST_APP = "app";

/**
 * Untergrenzen gegen die leere Menge.
 *
 * On 2026-09-21 (order 43a) the contract reader reads 25 field names and 6
 * paths; on 2026-09-11 (order 37a) it was 24 and 5, and until then this comment
 * still said 22 and 4 (REVIEW-37 §4). Die Grenzen liegen darunter, aber
 * deutlich ueber null: Sie sollen den Fall fangen, in dem das Lesen selbst
 * gescheitert ist (verschobene Datei, geaenderte Schreibweise im Host, leerer
 * Baum) — nicht den, in dem der Vertrag legitim kleiner wird.
 */
const MIN_FELDNAMEN = 15;
const MIN_PFADE = 3;

/**
 * Floors of the agent realm alone — for the second direction.
 *
 * The two floors above hold over both realms together, and the client realm
 * fills them on its own: with nothing read from the agent router or the agent
 * contracts they would still hold, and "the list covers what the agent realm
 * offers" would be a statement about nothing. Since modules B and C were
 * removed the agent realm declares three paths and ten field names (four and 14
 * before). The floors lie well below that and well above zero — they catch a
 * failed reading, not a contract that legitimately shrinks.
 */
const MIN_AGENT_PFADE = 2;
const MIN_AGENT_FELDNAMEN = 5;

/**
 * Floors for the response models read from `ANTWORTMODELLE`, per realm.
 *
 * Three agent models since modules B and C were removed (`Loesungsantwort`,
 * and since order W1-02 `SaveSolutionResponse`, `SymbolClassList`; the fourth,
 * `Reconsultantwort`, went with module C) and three client
 * models (`AufgabeAnsicht`, `AufgabenListe`, and since order 43
 * `InstanceView`). Below that, the reading of the tables failed — and the
 * UNREAD bound above would hold over nothing.
 */
const MIN_ANTWORTMODELLE_JE_REALM = 2;

/**
 * Every client response model must declare at least one field — order 43a.
 *
 * The floor under the field-set reading below, and it is the same kind of floor
 * as the two above: an equality held against an empty set holds against
 * anything. If `fieldsOfClass()` ever stops matching — a changed indentation
 * in the host, a model written with `Annotated`, a renamed base class — every
 * model would read as `[]`, the equality in `tests/solution-free.test.ts` would
 * be adjusted to match, and the bound would be gone without anyone noticing.
 * That is the failure this project keeps meeting (Client-Review 32b, B-1), so
 * it gets a floor rather than a comment.
 */
const MIN_FIELDS_PER_CLIENT_MODEL = 1;

/** Mindestens so viele Eintraege muessen einen echten Beleg tragen. */
const MIN_AKTUELL = 3;

/**
 * Obergrenze der Ausnahmeliste. Since the cut of modules B and C four terms
 * stand on `historisch`: the bound is reached exactly, and it is not raised.
 * Waechst sie, ist nicht die Grenze falsch, sondern die Erkennungsregel.
 */
export const MAX_HISTORISCH = 4;

export type Gestalt = "feld" | "pfad";
export type Art = "aktuell" | "historisch" | "schreibweise";

export type Spur = {
  /** Wie der Fund gemeldet wird. */
  name: string;
  /** Wonach in Quellbaum und `dist` gesucht wird. */
  muster: RegExp;
  /** Der Wortlaut, unter dem der Begriff im Vertrag stehen wuerde. */
  beleg: string;
  /** Feldname oder Pfad — davon haengt ab, welche Haelfte des Vertrags gilt. */
  gestalt: Gestalt;
  art: Art;
  /** Nur bei `historisch`: warum der Begriff trotz Abwesenheit stehen bleibt. */
  grund?: string;
  /** Nur bei `schreibweise`: der snake_case-Begriff, aus dem sie entsteht. */
  aus?: string;
};

/**
 * Was der Client nie nennen darf.
 *
 * Kein Fund ist und bleibt `reconsultTurns`: ein Zaehlerfeld des Client-Realms
 * ohne fuehrenden Schraegstrich. Alle Pfadmuster verlangen den Trenner.
 */
export const SPUREN: readonly Spur[] = [
  {
    name: "solution_md (das Loesungsfeld des heutigen Vertrags)",
    muster: /solution_md/,
    beleg: "solution_md",
    gestalt: "feld",
    art: "aktuell",
  },
  {
    name: "solutionMd (dasselbe Feld auf der Leitung)",
    muster: /solutionMd/,
    beleg: "solutionMd",
    gestalt: "feld",
    art: "schreibweise",
    aus: "solution_md",
  },
  {
    name: "solution_update (die neue Loesung aus Modul C)",
    muster: /solution_update/,
    beleg: "solution_update",
    gestalt: "feld",
    art: "historisch",
    grund:
      "The field of module C's answer at POST /reconsult; the Auftrag that archived modules B " +
      "and C took it away. It stays listed so that the name does not come back.",
  },
  {
    name: "solutionUpdate (dasselbe Feld auf der Leitung)",
    muster: /solutionUpdate/,
    beleg: "solutionUpdate",
    gestalt: "feld",
    art: "schreibweise",
    aus: "solution_update",
  },
  {
    name: "solution_markdown (Loesungsfeld vor dem Redesign)",
    muster: /solution_markdown/,
    beleg: "solution_markdown",
    gestalt: "feld",
    art: "historisch",
    grund:
      "Das Feld des Standes vor dem Redesign vom 2026-09-03; seither heisst es " +
      "solution_md. Es bleibt gelistet, damit der alte Name nicht zurueckkommt.",
  },
  {
    name: "solutionMarkdown (der alte Name auf der Leitung)",
    muster: /solutionMarkdown/,
    beleg: "solutionMarkdown",
    gestalt: "feld",
    art: "schreibweise",
    aus: "solution_markdown",
  },
  {
    name: "GET /api/oracle/solution (alter Stand, ohne Ausnahme)",
    muster: /\/api\/oracle\/solution/,
    beleg: "/api/oracle/solution",
    gestalt: "pfad",
    art: "historisch",
    grund:
      "Der Agent-Realm-Pfad vor dem Redesign vom 2026-09-03; Auftrag 29 hat auch " +
      "die letzte Route unter diesem Praefix entfernt. Ohne Ausnahme fuer /start.",
  },
  {
    name: "GET /get-solution (neuer Stand)",
    muster: /\/get-solution/,
    beleg: "/get-solution",
    gestalt: "pfad",
    art: "aktuell",
  },
  {
    name: "POST /reconsult (alter Stand)",
    muster: /\/reconsult/,
    beleg: "/reconsult",
    gestalt: "pfad",
    art: "historisch",
    grund:
      "Module C's agent route; the Auftrag that archived modules B and C took it away. It " +
      "stays listed so that the route does not come back.",
  },
  // --- Since order W1-02: the oracle sub-agent's way back --------------------
  //
  // Two agent routes and the two field names only the agent realm has. The
  // second direction below would report the paths as NOT COVERED without these
  // entries; the field names carry no solution stem, so nothing here would
  // notice them — they are listed because a client that named them would be
  // talking to the agent realm, and nothing in the browser has any business
  // there. `solutionMd` (the body of `save-solution`) is covered above, and
  // `symbolClasses` is not listed: the client realm names it too, the palette of
  // a subexercise (`TeilaufgabeAnsicht.symbol_classes`).
  {
    name: "POST /save-solution (the oracle saves its solution, order W1-02)",
    muster: /\/save-solution/,
    beleg: "/save-solution",
    gestalt: "pfad",
    art: "aktuell",
  },
  {
    name: "GET /symbol-classes (the oracle's class list, order W1-02)",
    muster: /\/symbol-classes/,
    beleg: "/symbol-classes",
    gestalt: "pfad",
    art: "aktuell",
  },
  {
    name: "sub_conversation_id (the saving sub-conversation, agent realm only)",
    muster: /sub_conversation_id/,
    beleg: "sub_conversation_id",
    gestalt: "feld",
    art: "aktuell",
  },
  {
    name: "subConversationId (the same field on the wire)",
    muster: /subConversationId/,
    beleg: "subConversationId",
    gestalt: "feld",
    art: "schreibweise",
    aus: "sub_conversation_id",
  },
  {
    name: "symbol_classes_md (the class list for the oracle, agent realm only)",
    muster: /symbol_classes_md/,
    beleg: "symbol_classes_md",
    gestalt: "feld",
    art: "aktuell",
  },
  {
    name: "symbolClassesMd (the same field on the wire)",
    muster: /symbolClassesMd/,
    beleg: "symbolClassesMd",
    gestalt: "feld",
    art: "schreibweise",
    aus: "symbol_classes_md",
  },
];

/** Pydantics `to_camel`, so weit die Vertraege es brauchen. */
export function camel(schlange: string): string {
  const teile = schlange.split("_");
  return (
    teile[0] +
    teile
      .slice(1)
      .map((teil) => (teil.length > 0 ? teil[0].toUpperCase() + teil.slice(1) : ""))
      .join("")
  );
}

/**
 * Python ohne Kommentare und ohne Docstrings.
 *
 * Pflicht, aus demselben Grund wie in `ohneKommentare()` der beiden Prueferinnen:
 * Der Host erklaert in Prosa, was er nicht mehr hat. Wer die Prosa mitliest,
 * belegt jeden Geist.
 */
function ohnePythonProsa(text: string): string {
  return text
    .replace(/"""[\s\S]*?"""/g, "")
    .replace(/'''[\s\S]*?'''/g, "")
    .replace(/(^|[^"'])#.*$/gm, "$1");
}

function hostQuelle(relativ: string): string {
  const pfad = join(HOST_WURZEL, relativ);
  if (!existsSync(pfad)) {
    throw new Error(
      `Vertragsmodul des Hosts nicht lesbar: ${pfad}\n` +
        "Ohne Vertrag ist die Spurenliste nicht pruefbar, und eine Pruefung ohne " +
        "Gegenstand besteht immer. Der Hostbaum wird ausschliesslich gelesen.",
    );
  }
  return ohnePythonProsa(readFileSync(pfad, "utf8"));
}

/** Alle Pfade, die eines der genannten Router-Module deklariert. */
function pfadeAus(module: readonly string[]): Set<string> {
  const pfade = new Set<string>();
  for (const modul of module) {
    const quelle = hostQuelle(modul);
    // `ORACLE_SOLUTION_PATH = "/get-solution/{subexerciseId}"`
    for (const treffer of quelle.matchAll(/^[A-Z][A-Z0-9_]*\s*=\s*["'](\/[^"']*)["']/gm)) {
      pfade.add(treffer[1]);
    }
    // Und der Fall, dass jemand den Pfad direkt in den Dekorator schreibt.
    for (const treffer of quelle.matchAll(
      /@(?:router|app)\.(?:get|post|put|patch|delete)\(\s*["'](\/[^"']*)["']/g,
    )) {
      pfade.add(treffer[1]);
    }
  }
  return pfade;
}

/** Alle Feldnamen, die eines der genannten Vertragsmodule deklariert. */
function feldnamenAus(module: readonly string[]): Set<string> {
  const namen = new Set<string>();
  for (const modul of module) {
    for (const treffer of hostQuelle(modul).matchAll(/^ {4}([a-z_][a-z0-9_]*)\s*:/gm)) {
      namen.add(treffer[1]);
    }
  }
  return namen;
}

/**
 * The response models a router names in its `ANTWORTMODELLE` table.
 *
 * `ANTWORTMODELLE: dict[str, type[A | B]] = { PATH: A, OTHER_PATH: B, }` — the
 * value side of every entry. The table is the host's own statement of which
 * model answers which route; its completeness per router is held by the host
 * suite (`tests/contract/test_loesungstragende_felder.py`,
 * `tests/oracle/test_invariante_s_routen.py`).
 */
function antwortmodelleAus(router: string): string[] {
  const tabelle = hostQuelle(router).match(/^ANTWORTMODELLE\b[^=]*=\s*\{([\s\S]*?)^\}/m);
  if (!tabelle) return [];
  return [...new Set([...tabelle[1].matchAll(/:\s*([A-Z][A-Za-z0-9_]*)\s*,?\s*$/gm)].map((t) => t[1]))];
}

/** Every `.py` file of the host's `app/`, relative to the host root. */
function hostPythonDateien(verzeichnis = join(HOST_WURZEL, HOST_APP)): string[] {
  const gefunden: string[] = [];
  for (const eintrag of readdirSync(verzeichnis)) {
    if (eintrag === "__pycache__") continue;
    const pfad = join(verzeichnis, eintrag);
    if (statSync(pfad).isDirectory()) gefunden.push(...hostPythonDateien(pfad));
    else if (eintrag.endsWith(".py")) gefunden.push(relative(HOST_WURZEL, pfad).split(sep).join("/"));
  }
  return gefunden;
}

/** Response model → the host file that defines it (`null`: defined nowhere). */
function definitionsorte(modelle: readonly string[]): Map<string, string | null> {
  const orte = new Map<string, string | null>(modelle.map((modell) => [modell, null]));
  for (const datei of hostPythonDateien()) {
    const quelle = hostQuelle(datei);
    for (const modell of modelle) {
      if (new RegExp(`^class ${modell}\\(`, "m").test(quelle)) orte.set(modell, datei);
    }
  }
  return orte;
}

/**
 * The field names one model declares in its **own** class block — order 43a.
 *
 * The block runs from `class <Name>(` to the next `class ` at column 0, or to
 * the end of the file for the last class in it (`AufgabenListe` is exactly
 * that today, so the fallback is not hypothetical). Docstrings and comments are
 * already gone: the source comes from `hostQuelle()`.
 *
 * Same shape of reading as `feldnamenAus()` — four spaces, then a snake_case
 * name, then a colon — and therefore the same two blind spots: it reads what a
 * model **declares**, not what it inherits, and not the fields of a nested
 * model (gap 4 above). `model_config = ConfigDict(...)` is not matched, because
 * it assigns rather than annotates.
 */
function fieldsOfClass(source: string, model: string): string[] {
  const start = new RegExp(`^class ${model}\\(`, "m").exec(source);
  if (!start) return [];
  const rest = source.slice(start.index + start[0].length);
  const next = /^class /m.exec(rest);
  const block = next ? rest.slice(0, next.index) : rest;
  return [...new Set([...block.matchAll(/^ {4}([a-z_][a-z0-9_]*)\s*:/gm)].map((t) => t[1]))];
}

/**
 * Client response model → the field names it declares.
 *
 * **Why the client realm only.** The agent realm's responses are *supposed* to
 * carry solution fields; holding their shape as an equality here would protect
 * nothing and would have to be rewritten whenever module B or C changes. What
 * the browser may receive is the question this file exists for, and there a new
 * field is a decision, not a detail.
 *
 * A model without a defining file is left out: `UNREAD` already reports it, and
 * an empty field list for it would trip `MIN_FIELDS_PER_CLIENT_MODEL` a second
 * time for the same cause.
 */
function responseFields(places: Map<string, string | null>): Map<string, string[]> {
  const fields = new Map<string, string[]>();
  for (const [model, file] of places) {
    if (file === null) continue;
    fields.set(model, fieldsOfClass(hostQuelle(file), model));
  }
  return fields;
}

export type Vertragslese = {
  pfade: Set<string>;
  feldnamen: Set<string>;
  agentPfade: Set<string>;
  agentFeldnamen: Set<string>;
  /** Field names of the client realm's contract modules — order 37a, E-1. */
  clientFeldnamen: Set<string>;
  /** Response model → defining host file, per realm, from the routers' `ANTWORTMODELLE`. */
  antwortmodelle: { agent: Map<string, string | null>; client: Map<string, string | null> };
  /**
   * Client response model → the fields it declares — order 43a.
   *
   * `clientFeldnamen` above is the flat union over the client realm's contract
   * modules, and a flat union answers only "does any field carry the solution
   * stem". It cannot answer "which fields does *this* response have", so a new
   * field on a client response joined the set and changed nothing. This map is
   * what `tests/solution-free.test.ts` holds as an equality.
   */
  clientResponseFields: Map<string, string[]>;
  /** Uebersetzt der Host wirklich nach camelCase? */
  camelIstVertrag: boolean;
  /**
   * The lists of contract modules this reading was made from — all of them, and
   * the agent realm's. Carried with the reading so that the check over the two
   * lists (`UNLISTED` below) can be handed other lists by a test.
   */
  contractModules: { all: readonly string[]; agent: readonly string[] };
};

export function liesVertrag(): Vertragslese {
  const clientModelle = definitionsorte(
    ROUTERMODULE.filter((modul) => modul !== AGENT_ROUTER).flatMap(antwortmodelleAus),
  );
  return {
    pfade: pfadeAus(ROUTERMODULE),
    feldnamen: feldnamenAus(VERTRAGSMODULE),
    agentPfade: pfadeAus([AGENT_ROUTER]),
    agentFeldnamen: feldnamenAus(AGENT_VERTRAGSMODULE),
    clientFeldnamen: feldnamenAus(CLIENT_VERTRAGSMODULE),
    antwortmodelle: {
      agent: definitionsorte(antwortmodelleAus(AGENT_ROUTER)),
      client: clientModelle,
    },
    clientResponseFields: responseFields(clientModelle),
    camelIstVertrag: /alias_generator\s*=\s*to_camel/.test(hostQuelle(ALIASMODUL)),
    contractModules: { all: VERTRAGSMODULE, agent: AGENT_VERTRAGSMODULE },
  };
}

/** Der Loesungsstamm, auf den die zweite Richtung achtet. */
const LOESUNGSSTAMM = /solution|loesung/i;

export type Spurenbefund = {
  meldungen: string[];
  belegt: string[];
  abwesend: string[];
  abgeleitet: string[];
  lese: Vertragslese;
};

/**
 * Die Pruefung der Liste selbst — als **Funktion ueber eine Liste**, nicht ueber
 * `SPUREN` direkt.
 *
 * Der Grund ist der Nachweis: Nur so kann `tests/solution-free.test.ts` ihr
 * einen Geisterbegriff vorlegen und belegen, dass sie darueber rot wird, ohne
 * dass jemand die echte Liste anfassen muesste. Eine Erkennungsregel, die
 * niemand fehlschlagen sehen kann, ist wieder genau der Waechter, gegen den
 * dieses Modul gebaut ist.
 */
export function pruefeSpuren(liste: readonly Spur[], lese: Vertragslese): Spurenbefund {
  const meldungen: string[] = [];
  const belegt: string[] = [];
  const abwesend: string[] = [];
  const abgeleitet: string[] = [];

  // --- Untergrenzen: hat die Vertragslese ueberhaupt etwas gelesen? ----------
  if (lese.feldnamen.size < MIN_FELDNAMEN) {
    meldungen.push(
      `die Vertragslese fand nur ${lese.feldnamen.size} Feldnamen (mindestens ` +
        `${MIN_FELDNAMEN} erwartet) — dann prueft sie nichts, statt etwas zu finden.`,
    );
  }
  if (lese.pfade.size < MIN_PFADE) {
    meldungen.push(
      `die Vertragslese fand nur ${lese.pfade.size} Pfade (mindestens ${MIN_PFADE} ` +
        "erwartet) — dann prueft sie nichts, statt etwas zu finden.",
    );
  }
  if (lese.agentPfade.size < MIN_AGENT_PFADE) {
    meldungen.push(
      `the contract reader found only ${lese.agentPfade.size} paths of the agent realm ` +
        `(at least ${MIN_AGENT_PFADE} expected) — then the coverage of the agent realm ` +
        "below holds over nothing.",
    );
  }
  if (lese.agentFeldnamen.size < MIN_AGENT_FELDNAMEN) {
    meldungen.push(
      `the contract reader found only ${lese.agentFeldnamen.size} field names of the agent ` +
        `realm (at least ${MIN_AGENT_FELDNAMEN} expected) — then the coverage of the agent ` +
        "realm below holds over nothing.",
    );
  }
  if (!lese.camelIstVertrag) {
    meldungen.push(
      `${ALIASMODUL} legt kein alias_generator=to_camel mehr fest — dann ist jede ` +
        "abgeleitete camelCase-Schreibweise dieser Liste eine Annahme.",
    );
  }

  const kommtVor = (spur: Spur) =>
    spur.gestalt === "pfad"
      ? [...lese.pfade].some((pfad) => pfad.startsWith(spur.beleg))
      : lese.feldnamen.has(spur.beleg);

  // --- Erste Richtung: jeder Begriff der Liste ist noch der richtige ---------
  for (const spur of liste) {
    if (spur.art === "aktuell") {
      if (kommtVor(spur)) belegt.push(spur.beleg);
      else
        meldungen.push(
          `GEIST: „${spur.beleg}" kommt in keinem Vertrag des Hosts vor. Entweder ` +
            "ist der Name veraltet — dann gehoert der heutige in die Liste und " +
            "dieser auf `historisch` — oder er war nie richtig.",
        );
      continue;
    }
    if (spur.art === "historisch") {
      if (!kommtVor(spur)) abwesend.push(spur.beleg);
      else
        meldungen.push(
          `FALSCH EINGEORDNET: „${spur.beleg}" steht wieder im Vertrag des Hosts. ` +
            "Ein Begriff, den der Vertrag heute fuehrt, ist nicht historisch.",
        );
      if (!spur.grund || spur.grund.length < 20 || !/Auftrag|Redesign/.test(spur.grund)) {
        meldungen.push(
          `OHNE GRUND: „${spur.beleg}" steht als historisch gefuehrt, ohne den Auftrag ` +
            "oder das Redesign zu nennen, der den Begriff abgeloest hat.",
        );
      }
      continue;
    }
    // schreibweise
    const grundbegriff = liste.find((andere) => andere.beleg === spur.aus);
    if (!grundbegriff) {
      meldungen.push(
        `OHNE GRUNDBEGRIFF: „${spur.beleg}" leitet sich aus „${spur.aus}" ab, und ` +
          "der steht nicht in dieser Liste.",
      );
    } else if (camel(grundbegriff.beleg) !== spur.beleg) {
      meldungen.push(
        `KEINE ABLEITUNG: aus „${grundbegriff.beleg}" wird auf der Leitung ` +
          `„${camel(grundbegriff.beleg)}", nicht „${spur.beleg}".`,
      );
    } else {
      abgeleitet.push(spur.beleg);
    }
  }

  if (belegt.length < MIN_AKTUELL) {
    meldungen.push(
      `nur ${belegt.length} Begriffe dieser Liste sind im Vertrag belegt ` +
        `(mindestens ${MIN_AKTUELL} erwartet) — eine Liste aus lauter Geschichte ` +
        "sucht nichts, was es gibt.",
    );
  }
  const historisch = liste.filter((spur) => spur.art === "historisch");
  if (historisch.length > MAX_HISTORISCH) {
    meldungen.push(
      `die Ausnahmeliste traegt ${historisch.length} Begriffe (hoechstens ` +
        `${MAX_HISTORISCH}) — eine Ausnahmeliste, die waechst, ersetzt die ` +
        "Erkennungsregel, statt sie zu ergaenzen.",
    );
  }

  // --- Zweite Richtung: deckt die Liste, was der Agent-Realm anbietet? -------
  for (const pfad of lese.agentPfade) {
    if (!liste.some((spur) => spur.muster.test(pfad))) {
      meldungen.push(
        `NICHT GEDECKT: der Agent-Realm bietet „${pfad}" an, und kein Muster ` +
          "dieser Liste trifft ihn. Dann beschreibt sie nicht mehr, wonach im " +
          "Bundle gesucht werden muss.",
      );
    }
  }
  for (const feld of lese.agentFeldnamen) {
    if (!LOESUNGSSTAMM.test(feld)) continue;
    if (!liste.some((spur) => spur.muster.test(feld))) {
      meldungen.push(
        `NICHT GEDECKT: die Antwort des Agent-Realms traegt das Feld „${feld}", ` +
          "und kein Muster dieser Liste trifft es.",
      );
    }
  }

  // --- Order 37a, E-1: the client realm's responses, and the modules read ----
  for (const feld of lese.clientFeldnamen) {
    if (LOESUNGSSTAMM.test(feld)) {
      meldungen.push(
        `FORBIDDEN: a client-realm contract carries the field "${feld}". A field ` +
          "with the solution stem in a response the browser receives must not " +
          "exist at all (invariant S) — this is not a gap in the list, it is the leak.",
      );
    }
  }
  // Every agent contract module is a contract module as well. Otherwise its
  // field names would be missing from the union above, and taking a module out
  // of the first list alone would leave every check here green.
  for (const modul of lese.contractModules.agent) {
    if (!lese.contractModules.all.includes(modul)) {
      meldungen.push(
        `UNLISTED: ${modul} is an agent contract module and not among the contract ` +
          "modules. Both lists name it, or its field names are not read.",
      );
    }
  }
  const realms = [
    ["agent", lese.antwortmodelle.agent, AGENT_VERTRAGSMODULE],
    ["client", lese.antwortmodelle.client, CLIENT_VERTRAGSMODULE],
  ] as const;
  for (const [realm, orte, gelesen] of realms) {
    if (orte.size < MIN_ANTWORTMODELLE_JE_REALM) {
      meldungen.push(
        `the contract reader found only ${orte.size} response models of the ${realm} ` +
          `realm in ANTWORTMODELLE (at least ${MIN_ANTWORTMODELLE_JE_REALM} expected) — ` +
          "then the bound below holds over nothing.",
      );
    }
    for (const [modell, datei] of orte) {
      if (datei === null) {
        meldungen.push(
          `UNREAD: the ${realm} response model "${modell}" is defined in no file under ` +
            `${HOST_APP}/ that this reader can find.`,
        );
      } else if (!gelesen.includes(datei)) {
        meldungen.push(
          `UNREAD: the ${realm} response model "${modell}" is defined in ${datei}, which ` +
            `is not among the ${realm} realm's contract modules read here. Its fields ` +
            "would pass this list unseen.",
        );
      }
    }
  }

  // --- Order 43a: the field set of every client response is actually read ----
  for (const [model, fields] of lese.clientResponseFields) {
    if (fields.length < MIN_FIELDS_PER_CLIENT_MODEL) {
      meldungen.push(
        `NO FIELDS READ: the client response model "${model}" declares no field this ` +
          "reader can find. Then the field set held against it is the empty set, and " +
          "an equality over the empty set holds against anything.",
      );
    }
  }

  return { meldungen, belegt, abwesend, abgeleitet, lese };
}

/** Die echte Liste gegen den echten Vertrag. Leere `meldungen` heisst: sie haelt. */
export function spurenbefund(): Spurenbefund {
  return pruefeSpuren(SPUREN, liesVertrag());
}
