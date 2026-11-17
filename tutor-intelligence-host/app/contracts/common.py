"""Gemeinsame Bausteine der Verträge.

Der Client spricht camelCase (TypeScript), der Host schreibt snake_case (Python).
`CamelModel` legt die Übersetzung an genau eine Stelle: Feldnamen bleiben im Code
pythonisch, auf der Leitung stehen sie exakt so, wie `ocr-contract.ts` sie nennt.
"""

from __future__ import annotations

from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    """Basis für alles, was die Prozessgrenze überquert.

    `populate_by_name=True`, damit Tests und interner Code beide Schreibweisen
    benutzen können; serialisiert wird immer camelCase (`by_alias=True` an der
    Ausgabestelle).
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
    )


class InstanceView(CamelModel):
    """The name of this instance on the wire — **exactly two fields** (order 43 §5).

    It answers `GET /api/instance` in the client realm and is embedded in the
    readiness answer. `extra="forbid"` so that nothing can be attached by hand;
    `tests/oracle/test_invariante_s_routen.py` holds the field set as an
    equality, so a third field turns that file red.

    **Why it stands in this file and not next to `InstanceIdentity`**
    (`app/core/instance.py`), where it stood first: the client tree reads the
    contract modules of the client realm to know which field names a browser can
    receive (`math-tutor-poc/scripts/spuren.ts`, `VERTRAGSMODULE`), and this file
    is one of them. A response model of the client realm in a module that reader
    does not read is reported there as `UNREAD` — its fields would pass the
    client's solution-trace check unseen. Found when the client suite was run
    against this order; the model moved, the reader was not touched.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    id: str
    label: str


# --- The client flow (order 54) ------------------------------------------------------
#
# Three answers the browser receives since order 54, all in **this** file for the
# reason `InstanceView` gives above: the client tree reads the contract modules
# of the client realm, and a response model anywhere else would be `UNREAD`
# there. Each forbids a field it does not declare. Since order 54c a fourth
# stands with them: `TutorSignedUrl`, the token route's answer to a text session.

#: The contract of the answer to `POST /api/subexercises/{subexerciseId}/prepare`.
PREPARE_CONTRACT: Final = "ai-math-tutor-prepare@v1"


class PrepareAccepted(CamelModel):
    """The answer to "this subexercise is about to be discussed" — **it can say nothing.**

    > Die Antwort ist bytegleich, egal ob keine Lösung existiert und ein Lauf
    > startet, ein Lauf schon läuft, eine Lösung (auch kuratiert) schon da ist,
    > die Teilaufgabe als unklar gilt.
    >
    > — order 54 §2, quoted, not translated

    One field, and its type admits **exactly one value**: a `Literal`. With
    `extra="forbid"` this model has a single possible instance, so no state of
    the host can find its way into the body — not by a new field and not by a
    value. That the whole answer (status, headers, body) is byte-identical in all
    four states is held by `tests/integration/test_prepare_route.py`.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    contract: Literal["ai-math-tutor-prepare@v1"] = PREPARE_CONTRACT


class TutorToken(CamelModel):
    """`GET /api/tutor/token` — **`{ token, voiceIdleSeconds, voiceReplyWaitSeconds }`
    and nothing else** (order 54 §3; the third field since order 56b).

    Since order 54c this is the answer of a **voice** session (WebRTC): the route
    asked without a parameter, or with `?mode=voice`. A text session gets
    `TutorSignedUrl` below.

    `token` is the short-lived conversation token ElevenLabs hands out for this
    instance's agent; the key it was bought with never leaves the host.
    `voice_idle_seconds` is the `config` row `tutor.voice_idle_seconds`, so that
    the client reads the silence limit instead of a constant (Grundsatz K).

    `voice_reply_wait_seconds` (order 56b) is the second limit of the voice
    mode, and it is **derived, not a row**: `solution_wait_seconds +
    long_poll_zuschlag_seconds`, in whole seconds, rounded up — the longest the
    agent legitimately waits for a tool of this host, and the number the
    console's ElevenLabs sheet names as the least `response_timeout_secs`. A
    learner who waits for the tutor's answer is not silent; the client lets the
    silence limit rest for at most this long, and takes the bound from here
    instead of from a constant (`app/oracle/tutor_voice.py`, `REPLY_WAIT_ROWS`).

    **Why "reply" and not the name of the order.** Order 56b calls the field
    `voiceAnswerWaitSeconds`. The stem of that name is one of `LOESUNGSNAMEN`
    (`tests/oracle/test_invariante_s_routen.py`) and of the client tree's
    `LOESUNGSWORTSCHATZ`: a field of the client realm that sounds like a
    solution, and both guards said so. Lino's decision of 2026-10-05: the field
    is renamed, the guards stay as they are.

    The agent id is deliberately **not** here: the host asks ElevenLabs for a
    token of *its* agent, and the browser has no say in which one.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    #: A frame against a malformed upstream answer, not a statement about the
    #: format of ElevenLabs' tokens: a value outside it never reaches a browser.
    token: str = Field(min_length=1, max_length=8192)
    voice_idle_seconds: int = Field(ge=1)
    #: A whole number of seconds and nothing else: by its type it can carry
    #: neither a key nor an agent id.
    voice_reply_wait_seconds: int = Field(ge=1)


class TutorSignedUrl(CamelModel):
    """`GET /api/tutor/token?mode=text` — **`{ signedUrl, voiceIdleSeconds,
    voiceReplyWaitSeconds }` and nothing else** (order 54c; the third field
    since order 56b, the same derived number as in `TutorToken`).

    A text session runs over a WebSocket, and the browser opens it with a signed
    URL: the address of a conversation with this instance's agent that ElevenLabs
    signs for the holder of the key, valid for 15 minutes. `signed_url` is that
    address, handed on **unchanged**. The name on the wire is the one the SDK
    takes it under — `signedUrl`, `PrivateWebSocketSessionConfig` in
    `@elevenlabs/client` 1.20.0 — so the client passes the member on as it is.

    **What it carries, and what it does not.** The key it was bought with never
    leaves the host. The agent id has no field of its own, here or in any other
    answer, and the browser does not choose the agent. The signed URL itself
    names the agent in its query, because ElevenLabs issues it that way
    (`…/conversation?agent_id=…&conversation_signature=…`) — Lino's decision of
    2026-10-04: the agent id is no secret, the key is.

    **It stands in no log line.** For 15 minutes it is an access; whoever reads
    it can start a conversation that is billed to this instance.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    #: A frame against a malformed upstream answer, as at `TutorToken.token` —
    #: and against the one mix-up this route could make: a conversation token is
    #: not an address, and never passes for one here.
    signed_url: str = Field(min_length=1, max_length=8192, pattern=r"^wss://\S+$")
    voice_idle_seconds: int = Field(ge=1)
    voice_reply_wait_seconds: int = Field(ge=1)


#: The one audio format the read-aloud asks ElevenLabs for, and what it answers with.
SPEECH_MEDIA_TYPE: Final = "audio/mpeg"


class SpeechRequest(CamelModel):
    """The body of `POST /api/tutor/tts`: a text and, since order 56c, the
    language of the session — and nothing else (order 54 §4).

    **No voice, no model:** the browser chooses neither. Since order 56c both
    come from the agent of this instance, one voice per language
    (`app/oracle/agent_voices.py`); until then they were two `config` rows. The
    text comes from the browser and is untrusted; it goes to the TTS provider
    and into nothing else — never into a prompt.

    `language` is the language the browser set when it connected to the tutor.
    It **selects** among the voices the agent has and reaches nothing else: not
    ElevenLabs, not a log line, and the text is not translated. Without it the
    agent's base language is spoken; a language the agent does not have is
    refused by name. **No list of languages stands here** — which ones exist is
    the agent's configuration. The pattern is a frame against a pathological
    body and says what a language code looks like, not which there are.

    The bound of `text` is a frame as well. The product limit is the row
    `tts.max_characters`, counted on the text that is actually sent.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    text: str = Field(min_length=1, max_length=20_000)
    language: str | None = Field(
        default=None, min_length=2, max_length=35, pattern=r"^[A-Za-z0-9]+(-[A-Za-z0-9]+)*$"
    )


class TutorSpeech(CamelModel):
    """`POST /api/tutor/tts` — the audio of one text, **as JSON** (order 54 §4).

    **The audio and nothing of the voice** (order 56c): which voice and which
    model read the text is the agent's configuration, and that does not reach
    the browser — no voice id, no model id, no language of the agent.

    `audio` is the MP3 ElevenLabs returned, base64-encoded. JSON and not raw
    bytes because every answer of the client realm is a closed model in
    `ANTWORTMODELLE` (`app/oracle/router_client.py`): the checks of Invariante S
    run over those models, in this tree and in the client's. A raw audio body
    would be the first client answer without one — a route whose shape nobody
    checks. The price is a third more bytes on `127.0.0.1`.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    media_type: Literal["audio/mpeg"] = SPEECH_MEDIA_TYPE
    audio: str = Field(min_length=1)


# --- The symbol catalog (order 49 §5) --------------------------------------------------
#
# `GET /api/symbol-catalog` answers with **one closed model**, and every model it
# is built from stands here, in this file, for the reason `InstanceView` gives:
# the client tree reads this file to know which field names a browser can
# receive, and a nested model in a file that reader does not read would bring
# its fields past it (`math-tutor-poc/scripts/spuren.ts`, gap 4).
#
# **Three things the wire shape decides, each on purpose:**
#
# * **A text by language is a map** `{locale: text}`, as in the catalog itself.
#   The route resolves nothing: which language a learner reads is the client's
#   decision, and the fallback is its too — per field, towards `fallbackLocale`.
# * **The six forms are six optional blocks**, of which exactly the one of
#   `explanationKind` is set. Each block is closed; a seventh form is a change
#   of this model and of the form function, not a member that slips through.
# * **The notes are a list, not an object.** Their order is content — the card
#   shows them in it — and an object with fixed members would lose it.
#
# **No bounds on lengths here.** What a symbol may carry is decided by the one
# form function, where it is written (`app/storage/symbol_forms.py`): the import
# and the console both pass it. A second set of numbers at the answer could only
# do one thing — turn a symbol the database holds into a 500 when it is read.
#
# **Not delivered:** why a form was chosen (`format_reason`), the sources, the
# mark "uncertain" and the superseded one-sentence explanation. They are notes
# of the people who wrote the catalog, kept in the database and in the export;
# a learner's browser has no use for them.

#: The contract of the answer to `GET /api/symbol-catalog`.
SYMBOL_CATALOG_CONTRACT: Final = "ai-math-tutor-symbol-catalog@v1"

#: What a class is — the four kinds of `app/storage/symbolstammdaten.kind_of`.
CatalogClassKind = Literal["superclass", "topic", "notation", "stage"]
#: The six forms an explanation can have.
ExplanationKind = Literal[
    "operator", "relation", "structure", "modifier", "named_symbol", "greek_letter"
]
#: The four notes a card can carry besides its form.
ExplanationNoteKind = Literal["ambiguity", "variants", "confusion", "later_use"]
#: The four ways a symbol is spoken.
SpeechMode = Literal["name", "pattern", "contextual", "silent"]
#: How the stage of a task selects among the symbols of its classes.
StageRule = Literal["cumulative", "exact"]


class CatalogModel(CamelModel):
    """Base of the catalog's wire models: camelCase, and **no member it does not declare**."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class CatalogClass(CatalogModel):
    """One class of the catalog, in the catalog's order."""

    id: str
    kind: CatalogClassKind
    #: The superclass of a topic; `null` for every other kind.
    parent_id: str | None
    label: dict[str, str]
    description: dict[str, str]


class OperatorBlock(CatalogModel):
    inputs: str
    operation: str
    output: str


class RelationBlock(CatalogModel):
    left_role: str
    right_role: str
    claim: str
    truth_condition: str


class StructurePart(CatalogModel):
    slot: str
    marker: str
    role: str


class StructureBlock(CatalogModel):
    layout: str
    parts: list[StructurePart]
    composition: str


class ModifierBlock(CatalogModel):
    position: str
    base: str
    effect: str


class NamedSymbolContext(CatalogModel):
    context: str
    meaning: str


class NamedSymbolBlock(CatalogModel):
    identity: str
    meaning_rule: str
    contexts: list[NamedSymbolContext]


class CanonicalNotation(CatalogModel):
    notation_latex: str
    meaning: str


class GreekLetterBlock(CatalogModel):
    alphabet_position: int
    lowercase_glyph: str
    uppercase_glyph: str
    heading: str
    #: Zero to six. With none, `noCanonicalUse` carries the statement the card
    #: shows instead of the heading.
    canonical_notations: list[CanonicalNotation]
    no_canonical_use: str | None


class ExplanationNote(CatalogModel):
    kind: ExplanationNoteKind
    text: str


class ExplanationContent(CatalogModel):
    """The typed content of a card in one language."""

    summary: str
    example_latex: str
    operator: OperatorBlock | None = None
    relation: RelationBlock | None = None
    structure: StructureBlock | None = None
    modifier: ModifierBlock | None = None
    named_symbol: NamedSymbolBlock | None = None
    greek_letter: GreekLetterBlock | None = None
    #: In the order the card shows them.
    notes: list[ExplanationNote]


class SpeechReading(CatalogModel):
    """One way a contextual symbol is spoken, and when."""

    when: str
    primary: str
    alternatives: list[str]
    roles: dict[str, str]


class SpeechExample(CatalogModel):
    """A formula and how it is spoken — the example the catalog carries per form."""

    latex: str
    spoken: str
    #: The texts put into the roles of the pattern; empty where there are none.
    values: dict[str, str]
    #: Which reading of a contextual symbol the example belongs to; else `null`.
    reading_index: int | None


class SymbolSpeech(CatalogModel):
    """How a symbol is spoken in one language — one shape for the four modes.

    `name` and `silent` carry no roles; `pattern` names its roles in
    `primary` as `{role}`; `contextual` carries its ways in `readings`, each
    with its own roles. `examples` holds one example for the first three modes
    and one per reading for the fourth.
    """

    mode: SpeechMode
    #: `null` for `silent` and for `contextual`.
    primary: str | None
    alternatives: list[str]
    roles: dict[str, str]
    readings: list[SpeechReading]
    examples: list[SpeechExample]


class SymbolExplanation(CatalogModel):
    """The card of a symbol in one language."""

    #: The composed card — Markdown with KaTeX. There for every language a
    #: symbol has.
    markdown: str
    #: The typed content the card was composed from, and the speech. `null` for
    #: a language whose card was delivered as text.
    content: ExplanationContent | None
    speech: SymbolSpeech | None


class CatalogSymbol(CatalogModel):
    """One symbol of the catalog."""

    id: str
    latex: str
    unicode: str | None
    #: The insert template with `#?` placeholders, where a symbol has one.
    insert: str | None
    label: dict[str, str]
    #: **Exactly one stage** — and the topic and notation classes next to it.
    stage_class_id: str
    class_ids: list[str]
    explanation_kind: ExplanationKind
    #: By language.
    explanations: dict[str, SymbolExplanation]


class WritingOrderEntry(CatalogModel):
    """The place of a symbol in the writing order of the catalog."""

    rank: int
    symbol_id: str
    #: The topic the symbol stands under in that order — or, for a symbol that
    #: belongs to no topic, its notation group. Exactly one of the two is set.
    priority_topic: str | None
    notation_class: str | None


class SymbolCatalog(CatalogModel):
    """`GET /api/symbol-catalog` — **the whole catalog, and nothing about tasks** (order 49 §5).

    > Liefert den ganzen Katalog: Klassen, Symbole, Erklärungen in allen
    > Sprachen, Reihenfolge, Grundzeichen, Stufenregel, Fallback-Sprache.
    >
    > — order 49 §5, quoted, not translated

    `revision` changes with **every** change of anything else in this answer —
    it is a hash of it (`app/oracle/symbol_catalog_view.py`). A client that
    holds an answer with the same revision holds this answer.

    Master data and two settings: no field here is about a sheet, a
    subexercise or a solution, so nothing in it can move when one is written.
    """

    contract: Literal["ai-math-tutor-symbol-catalog@v1"] = SYMBOL_CATALOG_CONTRACT
    revision: str
    fallback_locale: str
    stage_rule: StageRule
    #: The stage classes from the lowest to the highest — the order of the catalog.
    stage_order: list[str]
    #: The symbols shown in every task, in the order the operator set.
    base_symbols: list[str]
    classes: list[CatalogClass]
    symbols: list[CatalogSymbol]
    writing_order: list[WritingOrderEntry]


class Bbox(CamelModel):
    """Rechteck. Einheit ergibt sich aus dem Feld, das es benutzt.

    `sceneBounds` steht in Szenenkoordinaten, `bboxInRegion` in Rasterpixeln —
    dieselbe Struktur, zwei Bedeutungen. Die Rückabbildung besitzt allein der
    Client (`toSceneBbox`), der Host rechnet sie nie selbst um.

    `allow_inf_nan=False` spiegelt `isFiniteNumber()` aus dem TS-Vertrag: `Infinity`
    und `NaN` sind dort ausdrücklich keine gültigen Zahlen.
    """

    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)
    width: float = Field(allow_inf_nan=False)
    height: float = Field(allow_inf_nan=False)
